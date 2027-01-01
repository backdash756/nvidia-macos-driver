#!/usr/bin/env python3
"""NVMTLEncoderRate: the QP steering holds AverageBitRate and DataRateLimits against a model encoder (bits = C * 2^(-QP/6)).

Compiles plugin/NVMTLEncoderQuery.m, which includes it, and drives nver_next_qp / nver_coded alone. No GPU needed."""
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = r'''
#import <Foundation/Foundation.h>
#include <dlfcn.h>
#include "NVMTLEncoderQuery.m"
static int failed;
static void check(bool ok, const char *what, double a, double b) { printf("%s %-62s %8.3f %8.3f\n", ok ? "ok  " : "FAIL", what, a, b); failed += !ok; }
typedef struct { double rate, limit, seconds, fps, w, h, length, cost; int scene, gop; bool noTimes, jitter; } setup;
typedef struct { double mean, second, window; int lo, hi, step; } result;
static result run(setup s)
{
    nver_control c = { .rate = s.rate, .limit_bits = s.limit, .limit_seconds = s.seconds, .fps = s.noTimes ? s.fps : 0, .pixels = s.w * s.h };
    result r = { .lo = 99 }; static double t[100000], b[100000]; int n = (int)(s.length * s.fps), last = -1; double total = 0;
    unsigned seed = 1;
    for (int i = 0; i < n; i++) {
        seed = seed * 1103515245 + 12345;
        t[i] = i / s.fps + (s.jitter ? (seed >> 16 & 0xff) / 256. * .5 / s.fps : 0);
        const int qp = nver_next_qp(&c, s.noTimes ? NAN : t[i], 0);
        const bool key = i % s.gop == 0;
        double C = s.cost * s.w * s.h * (key ? 5 : 1) * (.9 + .2 * ((seed >> 20 & 0xff) / 256.));
        if (s.scene && i / s.scene % 2) C *= 6;
        b[i] = C * exp2(-qp / 6.); total += b[i];
        nver_coded(&c, qp, b[i], key);
        if (qp < r.lo) r.lo = qp;
        if (qp > r.hi) r.hi = qp;
        if (last >= 0 && abs(qp - last) > r.step) r.step = abs(qp - last);
        last = qp;
    }
    r.mean = total / s.length / s.rate;
    for (int i = 0; i < n; i++) {
        double one = 0, win = 0;
        for (int k = i; k < n && t[k] < t[i] + fmax(1, s.seconds); k++) { if (t[k] < t[i] + 1) one += b[k]; if (s.limit && t[k] < t[i] + s.seconds - 1e-9) win += b[k]; }
        if (t[i] > 2 && one / s.rate > r.second) r.second = one / s.rate;
        if (s.limit && t[i] > 2 && win / s.limit > r.window) r.window = win / s.limit;
    }
    return r;
}
int main(void)
{
    const setup hd = { .rate = 8e6, .fps = 30, .w = 1920, .h = 1080, .length = 60, .cost = 1.5, .gop = 250 };
    result r = run(hd);              check(fabs(r.mean - 1) < .03, "1080p30 at 8 Mbit/s: mean, worst second", r.mean, r.second); check(r.second < 1.6, "  worst second", r.second, r.hi);
    setup s = hd; s.scene = 90;      r = run(s); check(fabs(r.mean - 1) < .04, "content six times as costly every three seconds", r.mean, r.second); check(r.second < 2, "  worst second", r.second, r.hi);
    s = hd; s.fps = 60; s.rate = 2e7; r = run(s); check(fabs(r.mean - 1) < .03, "60 pictures per second, 20 Mbit/s", r.mean, r.second);
    s = hd; s.jitter = true;         r = run(s); check(fabs(r.mean - 1) < .03, "uneven times", r.mean, r.second);
    s = hd; s.noTimes = true;        r = run(s); check(fabs(r.mean - 1) < .03, "no times: from ExpectedFrameRate", r.mean, r.second);
    s = hd; s.gop = 30;              r = run(s); check(fabs(r.mean - 1) < .04, "an intra picture every second", r.mean, r.second);
    s = hd; s.limit = 1e7; s.seconds = 1; s.scene = 90; r = run(s); check(r.window < 1.25, "DataRateLimits 10 Mbit in one second: worst window", r.window, r.mean);
    s = hd; s.rate = 2e5;            r = run(s); check(r.hi == 51 && r.mean < 6, "a rate out of reach ends at QP 51", r.mean, r.hi);
    s = hd; s.rate = 9e8;            r = run(s); check(r.lo == 10 && r.mean < 1, "a rate nobody needs ends at QP 10", r.mean, r.lo);
    for (int qp = 10; qp <= 51; qp++) if ((int)(nver_quality_for_qp(qp) * -41. + 51. + .5) != qp) check(false, "Quality does not name its QP", qp, 0);
    nver_control c = { .rate = 1e6, .pixels = 1e6 };
    const double odd[][2] = { { NAN, 0 }, { 0, -1 }, { 5, 1e9 }, { 4, 0 }, { -3, 0 }, { 1e9, 0 }, { INFINITY, 0 } };
    bool sane = true;
    for (int i = 0; i < 7; i++) { const int qp = nver_next_qp(&c, odd[i][0], odd[i][1]); sane &= qp >= 10 && qp <= 51 && isfinite(c.qp) && isfinite(c.balance); nver_coded(&c, qp, i % 2 ? 0 : 3e4, !i); }
    check(sane, "odd times and lost pictures leave it sane", c.qp, c.balance);
    printf("%d failed\n", failed);
    return failed != 0;
}
'''

with tempfile.TemporaryDirectory() as t:
    src = Path(t) / "r.m"
    src.write_text(SOURCE)
    subprocess.run(["clang", "-arch", "x86_64", "-O1", "-fobjc-arc", "-w", "-I", str(ROOT / "plugin"), str(src), "-framework", "Foundation",
                    "-framework", "CoreMedia", "-framework", "CoreVideo", "-framework", "VideoToolbox", "-o", t + "/r"], check=True)
    sys.exit(subprocess.run([t + "/r"]).returncode)
