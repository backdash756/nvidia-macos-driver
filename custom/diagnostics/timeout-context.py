import argparse
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import datetime
from pathlib import Path
import struct


parser = argparse.ArgumentParser()
parser.add_argument("capture", type=Path)
args = parser.parse_args()
capture = args.capture
epoch, origin, _ = (capture / "clock.txt").read_text().split()
epoch, origin = float(epoch), int(origin)
record = struct.Struct("<7Q4I")


def events(module):
    data = (capture / f"{module}.bin").read_bytes()
    complete = len(data) // record.size * record.size
    for _, ticks, seq, _, _, _, cookie, event, head, sid, detail in record.iter_unpack(data[:complete]):
        yield (ticks - origin) / 1e9, seq, event, head, sid, detail, cookie


def outer_gap(times, start, stop):
    before = bisect_right(times, start)
    after = bisect_left(times, stop)
    if not before or after == len(times):
        return "outside coverage"
    return f"{(times[after] - times[before - 1]) * 1000:.1f} ms"


presents = {}
present_times = defaultdict(list)
gpu_marks = defaultdict(list)
timeouts = []
for t, seq, event, head, sid, detail, cookie in events("nvaccel"):
    if event == 1:
        presents[seq] = t
        present_times[head].append(t)
    elif event == 24:
        gpu_marks[sid].append((t, seq, detail, cookie))
    elif event == 5 and not detail:
        timeouts.append((t, seq, head, sid))

flip_times = defaultdict(list)
cursor_times = defaultdict(list)
for t, _, event, head, _, _, _ in events("nvrmfb"):
    if event == 20:
        flip_times[head].append(t)
    elif event == 30:
        cursor_times[head].append(t)

for stop, seq, head, sid in timeouts:
    start = presents.get(seq, stop)
    stamp = datetime.fromtimestamp(epoch + stop).astimezone().isoformat(timespec="milliseconds")
    print(f"{stamp}: S{stop:.3f}, head {head}, surface {sid}, present {seq}, waited {(stop-start)*1000:.1f} ms")
    for label, per_head in (("present", present_times), ("flip", flip_times), ("cursor", cursor_times)):
        print(f"  {label} gaps:", {h: outer_gap(times, start, stop) for h, times in sorted(per_head.items())})
    marks = gpu_marks[sid]
    split = bisect_left(marks, (start,))
    print("  surface marks near start:", marks[max(0, split - 2):split + 2])

print("Capture markers:")
if (capture / "marks.txt").exists():
    for line in (capture / "marks.txt").read_text().splitlines():
        tick, label = line.split(" ", 1)
        t = (int(tick) - origin) / 1e9
        print(f"  S{t:.3f} {label}")
