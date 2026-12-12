import argparse
from collections import defaultdict
from datetime import datetime
from pathlib import Path
import ctypes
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
operations = ("other", "flip", "cursor position", "cursor image", "VRAM grant", "VRAM release")


def rows(module):
    data = (capture / f"{module}.bin").read_bytes()
    complete = len(data) // record.size * record.size
    for _, ticks, seq, _, _, wait, held, event, head, _, detail in record.iter_unpack(data[:complete]):
        t = (ticks - origin) * scale
        if args.start <= t <= args.end:
            yield t, seq, event, head, detail, wait / 1e6, held / 1e6


render_ready = {seq: t for t, seq, event, *_ in rows("nvaccel") if event == 5 and seq}
gate_events = [row for row in rows("nvrmfb") if row[2] == 34]
stats = defaultdict(list)
for t, seq, _, head, operation, wait, held in gate_events:
    stats[head, operations[operation]].append((wait, held))

for (head, operation), timings in sorted(stats.items()):
    waits, holds = zip(*timings)
    print(f"Head {head} {operation}: {len(timings)} records, "
          f"max wait {max(waits):.2f} ms, max hold {max(holds):.2f} ms")

print("Longest gate waits:")
for t, seq, _, head, operation, wait, held in sorted(gate_events, key=lambda row: row[5], reverse=True)[:12]:
    stamp = datetime.fromtimestamp(epoch + t).astimezone().isoformat(timespec="milliseconds")
    entering = t - (wait + held) / 1000
    ready = render_ready.get(seq)
    after_ready = f", entered {(entering - ready) * 1000:.2f} ms after render-ready" if ready is not None else ""
    print(f"{stamp} S{t:.3f}: head {head}, {operations[operation]}, present {seq}, "
          f"wait {wait:.2f} ms, held {held:.2f} ms{after_ready}")
