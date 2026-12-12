import argparse
from bisect import bisect_left
from collections import defaultdict
from datetime import datetime
from pathlib import Path
import ctypes
import statistics
import struct


parser = argparse.ArgumentParser()
parser.add_argument("capture", type=Path)
parser.add_argument("--start", type=float, default=0)
parser.add_argument("--end", type=float, default=float("inf"))
args = parser.parse_args()
capture = args.capture
epoch, origin, _ = (capture / "clock.txt").read_text().split()
epoch, origin = float(epoch), int(origin)
timebase = (ctypes.c_uint32 * 2)()
assert not ctypes.CDLL("/usr/lib/libSystem.B.dylib").mach_timebase_info(ctypes.byref(timebase))
scale = timebase[0] / timebase[1] / 1e9
record = struct.Struct("<7Q4I")


def events(module):
    data = (capture / f"{module}.bin").read_bytes()
    complete = len(data) // record.size * record.size
    for _, ticks, seq, _, _, _, _, event, head, _, _ in record.iter_unpack(data[:complete]):
        t = (ticks - origin) * scale
        if args.start <= t <= args.end:
            yield t, seq, event, head


presents = defaultdict(list)
requests = defaultdict(list)
first_cursor = defaultdict(list)
ready = {}
for t, seq, event, head in events("nvaccel"):
    if event == 1:
        presents[head].append((t, seq))
    elif event == 5:
        ready[seq] = t
for t, seq, event, head in events("nvrmfb"):
    if event == 20:
        requests[head].append(t)
    elif event == 30:
        first_cursor[head].append(t)

for head, queue in sorted(presents.items()):
    if len(queue) < 3:
        continue
    gaps = [b[0] - a[0] for a, b in zip(queue, queue[1:])]
    median = statistics.median(gaps)
    print(f"Head {head}: {len(queue)} presents, median gap {median * 1000:.1f} ms, "
          f"{len(first_cursor[head])} cursor commits")
    if median > .07:
        continue
    for index in sorted(range(len(gaps)), key=gaps.__getitem__, reverse=True)[:6]:
        gap = gaps[index]
        if gap < .055:
            continue
        start, seq = queue[index]
        stop, _ = queue[index + 1]
        timings = requests[head]
        before, after = bisect_left(timings, start), bisect_left(timings, stop)
        stamp = datetime.fromtimestamp(epoch + start).astimezone().isoformat(timespec="milliseconds")
        wait = f"first render-ready after {(ready[seq] - start) * 1000:.1f} ms" if seq in ready else "render-ready not captured"
        print(f"  {stamp} S{start:.3f}–{stop:.3f}: {gap * 1000:.1f} ms between presents, "
              f"{after - before} flip events inside, {wait}")
        print("    Other heads, presents in pause:", {
            h: bisect_left(values, (stop,)) - bisect_left(values, (start,))
            for h, values in sorted(presents.items()) if h != head
        })
