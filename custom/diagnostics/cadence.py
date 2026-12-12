import argparse
from bisect import bisect_right
from collections import defaultdict
import ctypes
from pathlib import Path
import struct
from statistics import median

p = argparse.ArgumentParser()
p.add_argument('capture', type=Path)
p.add_argument('start', type=float)
p.add_argument('end', type=float)
a = p.parse_args()
r=struct.Struct("<7Q4I")
origin=int((a.capture/"clock.txt").read_text().split()[1])
timebase=(ctypes.c_uint32*2)()
assert not ctypes.CDLL("/usr/lib/libSystem.B.dylib").mach_timebase_info(ctypes.byref(timebase))
scale=timebase[0]/timebase[1]/1e9


def rows(module):
    b=(a.capture/(module+".bin")).read_bytes()
    for _,ticks,seq,_,_,_,cookie,event,head,_,detail in r.iter_unpack(b[:len(b)-len(b)%r.size]):
        t=(ticks-origin)*scale
        if t>a.end:
            break
        if t>=a.start:
            yield t,seq,cookie,event,head,detail

link={}
times=defaultdict(list)
end=a.start
for t,seq,cookie,ev,h,d in rows("nvrmfb"):
    end=max(t,end)
    if ev==21:
        link[d]=h
    if ev==20:
        times[h].append(t)
holds=defaultdict(list)
presents={}
for t,seq,cookie,ev,h,d in rows("nvaccel"):
    if ev==1:
        presents[seq]=t
    if (ev==22 and d in (2,3) or ev==32) and h in link and seq in presents:
        holds[link[h]].append((presents[seq],t))
for h,ts in sorted(times.items()):
    gaps=[1000*(b-a) for a,b in zip(ts,ts[1:]) if b-a<0.1]
    near=[]
    for start,stop in holds[h]:
        left=bisect_right(ts,start)-1
        right=bisect_right(ts,stop)
        if left>=0 and right<len(ts):
            near.append((ts[right]-ts[left])*1000)
    if gaps and end>a.start:
        print(f"head {h}: {len(ts)/(end-a.start):.1f}/s; inter-flip ms <100: "
              f"median {median(gaps):.3f}, p95 {sorted(gaps)[int(.95*(len(gaps)-1))]:.3f}; "
              f"{len(near)} intervals across held frames, median {median(near) if near else float('nan'):.3f} ms")
