import argparse
from collections import Counter
import heapq
from pathlib import Path
import struct

parser = argparse.ArgumentParser()
parser.add_argument("capture", type=Path)
args = parser.parse_args()
rec = struct.Struct("<7Q4I")


def records(source):
    data = (args.capture / (source + '.bin')).read_bytes()
    stop = len(data) - len(data) % rec.size
    for _, tick, seq, mem, surf, addr, cookie, ev, head, sid, detail in rec.iter_unpack(data[:stop]):
        yield tick, source, seq, mem, surf, addr, cookie, ev, head, sid, detail


previous_cookie = {}
releases = set()
surfaces = {}
backings = {}
requests = {}
domains = set()
active = {}
pending = {}
flips = {}
c = Counter()
for t, module, seq, mem, surf, addr, cookie, ev, head, sid, detail in heapq.merge(
    records('nvaccel'), records('nvrmfb')
):
    if module == 'nvaccel':
        if ev == 2:
            backings[seq] = (mem, cookie, sid)
        continue
    if ev == 21:
        if cookie:
            c['direct requests'] += 1
            if (mem, cookie) in releases:
                c['request after observed release'] += 1
            old = backings.get(seq)
            if old and old != (mem, cookie, sid):
                c['backing differs from request'] += 1
        requests[seq] = (head, mem, surf, addr, cookie)
        domains.add((detail, head))
    elif ev == 23:
        if mem in previous_cookie and previous_cookie[mem] != cookie:
            c['handle reuse with new cookie'] += 1
        previous_cookie[mem] = cookie
    elif ev == 13:
        releases.add((mem, cookie))
    elif ev in (14, 15, 16):
        key = head, surf
        if ev == 15:
            surfaces[key] = (mem, cookie)
        elif ev == 14:
            current = surfaces.get(key)
            if current is not None and current != (mem, cookie):
                c['cache hit on wrong observed generation'] += 1
        else:
            if active.get(head) == surf:
                c['eviction of surface last latched on its head'] += 1
            if pending.get(head) == surf:
                c['eviction of surface awaiting latch on its head'] += 1
            surfaces.pop(key, None)
    elif ev == 17:
        flips[head, seq] = (surf, addr, cookie)
    elif ev == 18:
        if detail == 0x80000000:
            pending[head] = surf
            flip = flips.get((head, seq))
            req = requests.get(cookie)
            if flip and req and (req[0], req[3], req[4]) != (head, flip[1], flip[2]):
                c['request differs from accepted commit'] += 1
    elif ev == 19:
        active[head] = surf
        pending.pop(head, None)
print('pipe/head pairs:', sorted(domains))
print(dict(c))
