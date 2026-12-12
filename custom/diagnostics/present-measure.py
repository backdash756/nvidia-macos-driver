import argparse
from collections import Counter, defaultdict
import ctypes
from datetime import datetime
import json
from pathlib import Path
import re
import struct

rec = struct.Struct("<7Q4I")
parser = argparse.ArgumentParser()
parser.add_argument("capture", type=Path)
parser.add_argument("--start", type=float, default=16.0)
parser.add_argument("--end", type=float, default=float("inf"))
args = parser.parse_args()
p = args.capture
timebase = (ctypes.c_uint32 * 2)()
assert not ctypes.CDLL("/usr/lib/libSystem.B.dylib").mach_timebase_info(ctypes.byref(timebase))
scale = timebase[0] / timebase[1] / 1e9
epoch, start, _ = (p / "clock.txt").read_text().split()
start = int(start)
print("Start:", datetime.fromtimestamp(float(epoch)).astimezone().isoformat(),
      "; range:", args.start, args.end, "; mode:", json.loads((p / "mode.json").read_text()))
if (p / "marks.txt").exists():
    for line in (p / "marks.txt").read_text().splitlines():
        tick, label = line.split(' ', 1)
        print(f"Mark {(int(tick)-start)*scale:.3f}: {label}")

registry = {}
for group in re.split(r"\+-o NVRMFramebuffer", (p / "start.txt").read_text())[1:]:
    registry_id = re.search(r'class NVRMNVDAFramebuffer, id (0x[0-9a-f]+)', group)
    idx = re.search(r'"IOFBDependentIndex" = (\d+)', group)
    edid = re.search(r'"IODisplayEDID" = <([0-9a-f]+)>', group)
    if not (registry_id and idx and edid):
        continue
    block = bytes.fromhex(edid[1])
    for offset in range(54, 126, 18):
        item = block[offset:offset+18]
        if item[:5] == b"\0\0\0\xfc\0":
            registry[int(registry_id[1], 16)] = int(idx[1]), item[5:].split(b'\n')[0].decode('ascii','replace').strip()


def records(module):
    b = (p / f"{module}.bin").read_bytes()
    for serial, ticks, sequence, memory, surface, address, cookie, event, head, sid, detail in rec.iter_unpack(
        b[:len(b) - len(b) % rec.size]
    ):
        t = (ticks - start) * scale
        if t > args.end:
            break
        if t >= args.start:
            yield t, sequence, address, cookie, event, head, sid, detail


a = defaultdict(Counter)
holds_in_row = Counter()
longest_hold_run = Counter()
recent = []
fallback_held = defaultdict(list)
previous_present = {}
contended_held = defaultdict(list)
render_timeout = set()
latest = args.start
for t, seq, addr, cookie, ev, head, sid, detail in records("nvaccel"):
    latest = max(latest, t)
    if ev == 1:
        a[head]["present"] += 1
        previous_present[seq] = t
    elif ev == 2:
        a[head]["direct candidate"] += 1
        holds_in_row[head] = 0
    elif ev == 5 and not detail:
        a[head]["render timeout"] += 1
        render_timeout.add(seq)
        recent.append((t, head, "render timeout", seq, sid))
    elif ev == 8 and not detail:
        a[head]["forced copy"] += 1
        recent.append((t, head, "forced copy", seq, sid))
    elif ev == 10:
        a[head]["copied"] += 1
        holds_in_row[head] = 0
    elif ev == 22:
        label = {1:"held async busy", 2:"held unconfirmed source", 3:"held at lock miss"}.get(detail, "held")
        a[head][label] += 1
        if detail == 3:
            contended_held[head].append((t - previous_present.get(seq, t)) * 1000)
        if detail == 2:
            holds_in_row[head] += 1
            longest_hold_run[head] = max(longest_hold_run[head], holds_in_row[head])
            fallback_held[head].append((t - previous_present.get(seq, t)) * 1000)
            recent.append((t, head, label, seq, sid))
    elif ev == 32:
        a[head]["direct held at GPU timeout"] += 1
        recent.append((t, head, "direct held at GPU timeout", seq, sid))
    elif ev == 25:
        a[head][f"fallback reason {detail}"] += 1

f = defaultdict(Counter)
mapped = {}
for t, seq, addr, cookie, ev, head, sid, detail in records("nvrmfb"):
    latest = max(latest, t)
    if ev == 18:
        if addr in registry:
            mapped[head] = registry[addr]
        if detail != 0x80000000:
            f[head]["refused commit"] += 1
    elif ev == 19:
        f[head]["latch"] += 1
    elif ev == 21:
        kind = "direct request" if cookie else "HOME request"
        f[head][kind] += 1
        if seq in render_timeout:
            f[head][kind + " after timeout"] += 1
        if not cookie:
            recent.append((t, head, kind, seq, sid))
    elif ev == 26:
        f[head]["topology"] += 1
    elif ev == 27:
        f[head]["hardware vblank"] += 1
    elif ev == 29:
        f[head]["timer vblank"] += 1
    elif ev == 31:
        f[head]["head control"] += 1

print("Last usable event:", round(latest, 3), "s")
for head, counts in sorted(a.items()):
    print("Pipe", head, ":", dict(counts))
    short = sorted(contended_held[head])
    if short:
        print("  Lock-hold decision median/max ms:", round(short[len(short)//2], 3), round(short[-1], 3))
    delays = sorted(fallback_held[head])
    if delays:
        print("  Hold decision median/max ms:", round(delays[len(delays)//2], 3), round(delays[-1], 3),
              "longest consecutive holds:", longest_hold_run[head])
for head, counts in sorted(f.items()):
    print("Head", head, mapped.get(head), ":", dict(counts))
print("Ring gap entries:", len((p / "gaps.txt").read_text().splitlines()))
print("Last exceptional events: seconds, pipe or head, kind, token, surface ID")
for t, head, name, seq, sid in sorted(recent)[-20:]:
    print(round(t, 3), head, name, seq, sid)
