#!/usr/bin/env python3
"""Compare display callbacks and cursor/head commits to a reported scanout failure."""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
import ctypes
from datetime import datetime
import math
from pathlib import Path
import struct

RECORD = struct.Struct("<7Q4I")
ACTUAL, DELIVERED, TIMER, CURSOR, CONTROL = range(27, 32)
CONTROL_NAMES = ("active", "displays", "mode", "format", "bpc", "output-LUT", "VRR")


def clock_scale():
    info = (ctypes.c_uint32 * 2)()
    lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
    if lib.mach_timebase_info(ctypes.byref(info)) or not info[1]:
        raise RuntimeError("Cannot read the Mach clock timebase")
    return info[0] / info[1] / 1e9


def percentile(values, proportion):
    ordered = sorted(values)
    return ordered[math.floor((len(ordered) - 1) * proportion)] if ordered else None


def cadence(times, start, end):
    return [1000 * (b - a) for a, b in zip(times, times[1:]) if start <= b <= end]


def rows(path):
    with path.open("rb") as stream:
        while True:
            data = stream.read(1024 * RECORD.size)
            if not data:
                return
            yield from RECORD.iter_unpack(data[:len(data) - len(data) % RECORD.size])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--start", type=float, default=1.0, help="Seconds after capture start")
    parser.add_argument("--end", type=float, default=math.inf)
    args = parser.parse_args()
    wall, ticks, fix = (args.capture / "clock.txt").read_text().split()
    scale = clock_scale()
    t0 = int(ticks)
    print("Capture began", datetime.fromtimestamp(float(wall)).astimezone().isoformat(),
          "HOME-after-copy =", fix)
    print("Ring gaps:", len((args.capture / "gaps.txt").read_text().splitlines()))
    mark_file = args.capture / "marks.txt"
    if mark_file.exists():
        for line in mark_file.read_text().splitlines():
            mark, label = line.split(" ", 1)
            print(f"Mark {(int(mark) - t0) * scale:.3f}s:", label)
    vblanks = defaultdict(lambda: defaultdict(list))
    controls = defaultdict(list)
    copies = defaultdict(lambda: defaultdict(list))
    totals = defaultdict(Counter)
    for _, tick, seq, _, _, _, cookie, event, head, sid, detail in rows(args.capture / "nvrmfb.bin"):
        at = (tick - t0) * scale
        if at > args.end:
            break
        if event in (ACTUAL, DELIVERED, TIMER):
            vblanks[head][event].append(at)
        if at < args.start:
            continue
        totals[head][event] += 1
        if event == CONTROL:
            flags = [label for i, label in enumerate(CONTROL_NAMES) if sid & (1 << i)]
            controls[head].append((round(at, 3), flags, f"{detail:#x}", round(cookie * scale * 1000, 3)))
        if event == CURSOR and (sid or detail != 0x80000000):
            controls[head].append((round(at, 3), ["cursor-surface"] if sid else ["cursor-refused"],
                                   f"{detail:#x}", round(cookie * scale * 1000, 3)))
    for _, tick, seq, _, _, _, _, event, head, sid, detail in rows(args.capture / "nvaccel.bin"):
        at = (tick - t0) * scale
        if at > args.end:
            break
        if event in (1, 10, 22):
            copies[head][event].append(at)
    if not any(totals[h][ACTUAL] for h in totals):
        print("No hardware-vblank records in this range. Check the loaded NVRMFB UUID and trace range.")
    for head in sorted(vblanks.keys() | controls.keys() | copies.keys()):
        if head >= 8:
            continue
        print(f"Head {head}:")
        times = vblanks[head]
        for kind, label in ((ACTUAL, "NVKMS hardware callback"), (DELIVERED, "IOGraphics delivered"),
                            (TIMER, "timer fallback")):
            intervals = cadence(times[kind], args.start, args.end)
            p50 = percentile(intervals, 0.5)
            p95 = percentile(intervals, 0.95)
            longest = sorted(((b - a, b) for a, b in zip(times[kind], times[kind][1:])
                              if args.start <= b <= args.end), reverse=True)[:3]
            print(f"  {label}: {totals[head][kind]}, median/p95 ms: "
                  f"{None if p50 is None else round(p50, 3)}/{None if p95 is None else round(p95, 3)}, "
                  f"long gaps (end s, ms): {[(round(t, 3), round(d * 1000, 3)) for d, t in longest]}")
        irq = times[ACTUAL]
        nearest_preceding = [1000 * (t - irq[i - 1]) for t in times[DELIVERED]
                             if t >= args.start and (i := bisect_right(irq, t))]
        if nearest_preceding:
            print("  Delivered vs latest preceding HW callback, p95 ms:",
                  round(percentile(nearest_preceding, 0.95), 3))
        print("  Present/copy/held:", *(sum(t >= args.start for t in copies[head][kind]) for kind in (1, 10, 22)))
        print("  Cursor commits / head changes:", totals[head][CURSOR], totals[head][CONTROL])
        for item in controls[head][:20]:
            print("  Exceptional cursor or head control (s, flags, status, ms):", item)


if __name__ == "__main__":
    main()
