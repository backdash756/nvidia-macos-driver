import argparse
from collections import defaultdict
from pathlib import Path
import ctypes
import struct


parser = argparse.ArgumentParser()
parser.add_argument("capture", type=Path)
parser.add_argument("--over-ms", type=float, default=75)
args = parser.parse_args()
origin = int((args.capture / "clock.txt").read_text().split()[1])
timebase = (ctypes.c_uint32 * 2)()
assert not ctypes.CDLL("/usr/lib/libSystem.B.dylib").mach_timebase_info(ctypes.byref(timebase))
scale = timebase[0] / timebase[1] / 1e9
record = struct.Struct("<7Q4I")
operations = ("other", "flip", "cursor position", "cursor image", "VRAM grant", "VRAM release")
events = []
data = (args.capture / "nvrmfb.bin").read_bytes()
for _, ticks, seq, _, _, wait, held, event, head, _, detail in record.iter_unpack(data[:len(data) // record.size * record.size]):
    if event != 34:
        continue
    released = (ticks - origin) * scale
    acquired = released - held / 1e9
    entered = acquired - wait / 1e9
    events.append((entered, acquired, released, wait / 1e6, head, seq, operations[detail]))

for entered, acquired, _, wait, head, seq, operation in sorted(events, key=lambda event: event[3], reverse=True):
    if wait < args.over_ms:
        break
    by_holder = defaultdict(float)
    for _, other_acquired, other_released, _, owner, _, owner_operation in events:
        overlap = min(acquired, other_released) - max(entered, other_acquired)
        if overlap >= .0007:
            by_holder[owner, owner_operation] += overlap * 1000
    print(f"S{entered:.3f}–{acquired:.3f} head {head} {operation} {seq}, waited {wait:.2f} ms")
    print("Estimated overlap in ms:", {key: round(value, 2) for key, value in sorted(by_holder.items())})
