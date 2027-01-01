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
    nver_control c = { .rate = s.rate, .limit = { { s.limit, s.seconds } }, .fps = s.noTimes ? s.fps : 0, .pixels = s.w * s.h };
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
        nver_coded(&c, qp, b[i], 0, key, false);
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
// As nver_encode: a picture far too large is coded again. Quiet pictures, then a cut to ones `jump` times as costly.
typedef struct { double mean, window, low; int again, keys; } cut_result;
static cut_result cut(nver_control c, double jump, bool retry)
{
    cut_result r = { .low = 1e9 }; static double b[600]; double total = 0;
    for (int i = 0; i < 600; i++) {
        int qp = nver_next_qp(&c, i / 30., 1 / 30.);
        bool key = i % 120 == 0, twice = false;
        const double P = c.pixels * .2 * (i / 75 % 2 ? jump : 1); double bits = 0;
        for (int k = 0; k < NVER_TRIES; k++) {
            bits = P * (key || i % 75 == 0 ? 4 : 1) * exp2(-qp / 6.);
            const int higher = retry ? nver_again_qp(&c, qp, bits, key) : qp;
            if (higher <= qp || k + 1 == NVER_TRIES) break;
            qp = higher; key = twice = true;
        }
        r.again += twice; r.keys += key;
        const double fill = nver_fill(&c, bits);
        nver_coded(&c, qp, bits, fill, key, twice);
        b[i] = bits + fill; total += b[i];
        if (i >= 29) { double w = 0; for (int k = i - 29; k <= i; k++) w += b[k]; r.window = fmax(r.window, w); r.low = fmin(r.low, w); }
    }
    r.mean = total / 20 / c.rate;
    return r;
}
static void filler(int codec)
{
    static const uint8_t sps[] = { 0x67, 0x4d, 0x40, 0x1f, 0x95, 0x90, 0x05, 0x00, 0x5b, 0xb0, 0x10, 0x08 }, pps[] = { 0x68, 0xcb, 0x8f, 0x20 };
    static const uint8_t vps5[] = { 0x40, 1, 0x0c, 1, 0xff, 0xff, 1, 0x60, 0, 0, 3, 0, 0x90, 0, 0, 3, 0, 0, 3, 0, 0x5d, 0x95, 0x98, 9 };
    static const uint8_t sps5[] = { 0x42, 1, 1, 1, 0x60, 0, 0, 3, 0, 0x90, 0, 0, 3, 0, 0, 3, 0, 0x5d, 0xa0, 2, 0x80, 0x80, 0x2d, 0x16, 0x59, 0x59, 0xa4, 0x93, 0x2b, 0xc0, 0x5a, 0x80, 0x80, 0x80, 0xa0 };
    static const uint8_t pps5[] = { 0x44, 1, 0xc1, 0x72, 0xb4, 0x62, 0x40 };
    CMFormatDescriptionRef f = NULL; CMBlockBufferRef d = NULL; CMSampleBufferRef sample = NULL;
    OSStatus st = codec == NVEQ_HEVC ? CMVideoFormatDescriptionCreateFromHEVCParameterSets(NULL, 3, (const uint8_t *[]){ vps5, sps5, pps5 }, (size_t[]){ sizeof vps5, sizeof sps5, sizeof pps5 }, 4, NULL, &f)
                                     : CMVideoFormatDescriptionCreateFromH264ParameterSets(NULL, 2, (const uint8_t *[]){ sps, pps }, (size_t[]){ sizeof sps, sizeof pps }, 4, &f);
    static uint8_t slice[9] = { 0, 0, 0, 5, 1, 2, 3, 4, 5 }; const size_t size = sizeof slice;
    CMBlockBufferCreateWithMemoryBlock(NULL, slice, size, kCFAllocatorNull, NULL, 0, size, 0, &d);
    CMSampleBufferCreateReady(NULL, d, f, 1, 1, &(CMSampleTimingInfo){ CMTimeMake(1, 30), CMTimeMake(7, 30), kCMTimeInvalid }, 1, &size, &sample);
    CFDictionarySetValue((void *)CFArrayGetValueAtIndex(CMSampleBufferGetSampleAttachmentsArray(sample, true), 0), CFSTR("NotSync"), kCFBooleanTrue);
    nver_sample_size = CMSampleBufferGetTotalSampleSize; nver_sample_attachments = CMSampleBufferGetSampleAttachmentsArray;
    CMSampleBufferRef n = nver_filled(sample, codec, 100); uint8_t out[109] = { 0 };
    bool ok = !st && n && CMSampleBufferGetTotalSampleSize(n) == 109 && !CMBlockBufferCopyDataBytes(CMSampleBufferGetDataBuffer(n), 0, 109, out) && !memcmp(out, slice, 9) &&
        out[9] == 0 && out[10] == 0 && out[11] == 0 && out[12] == 96 && out[108] == 0x80 && out[107] == 0xff && (codec == NVEQ_HEVC ? out[13] == 76 && out[14] == 1 : out[13] == 12) &&
        CMTimeCompare(CMSampleBufferGetPresentationTimeStamp(n), CMTimeMake(7, 30)) == 0 &&
        CFDictionaryGetValue(CFArrayGetValueAtIndex(CMSampleBufferGetSampleAttachmentsArray(n, false), 0), CFSTR("NotSync")) == kCFBooleanTrue;
    check(ok, codec == NVEQ_HEVC ? "HEVC: a filler NAL unit behind the slices" : "H.264: a filler NAL unit behind the slices", n ? CMSampleBufferGetTotalSampleSize(n) : 0, st);
    check(!nver_filled(sample, codec, 5), "  none too short for one", 0, 0);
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
    for (int i = 0; i < 7; i++) { const int qp = nver_next_qp(&c, odd[i][0], odd[i][1]); sane &= qp >= 10 && qp <= 51 && isfinite(c.qp) && isfinite(c.balance); nver_coded(&c, qp, i % 2 ? 0 : 3e4, 0, !i, false); }
    check(sane, "odd times and lost pictures leave it sane", c.qp, c.balance);
    nver_control q = { .rate = 4e6, .pixels = 1280 * 720, .limit = { { 5e6, 1 } } };
    cut_result with = cut(q, 60, true), without = cut(q, 60, false);
    check(with.window <= 5e6 && with.again > 0 && with.again < 12, "a cut to 60 times the cost stays under a hard limit", with.window / 5e6, with.again);
    check(without.window > 5e6, "NEG: not without coding it again", without.window / 5e6, without.again);
    q.limit[1].bits = 6e6; q.limit[1].seconds = 2; with = cut(q, 60, true); check(with.window <= 5e6 && with.mean < .76, "the second pair of DataRateLimits counts", with.window / 5e6, with.mean);
    q = (nver_control){ .rate = 4e6, .pixels = 1280 * 720, .mode = NVER_CONSTANT, .buffer = 1 }; with = cut(q, 60, true);
    check(fabs(with.mean - 1) < .01 && with.window < 8e6, "constant rate: mean, and within a buffer of a second", with.mean, with.window / 4e6);
    q.pixels = 1000; with = cut(q, 1, true); check(fabs(with.low / 4e6 - 1) < .01 && fabs(with.window / 4e6 - 1) < .01, "  filled every second when there is nothing to code", with.low / 4e6, with.window / 4e6);
    q = (nver_control){ .rate = 1e6, .pixels = 1280 * 720, .qp_low = 20, .qp_high = 30 }; bool inside = true;
    for (int i = 0; i < 300; i++) { const int qp = nver_next_qp(&q, i / 30., 0), up = nver_again_qp(&q, qp, 1e9, true); inside &= qp >= 20 && qp <= 30 && up <= 30; nver_coded(&q, qp, i / 50 % 2 ? 1e6 : 100, 0, !i, false); }
    check(inside, "MinAllowedFrameQP and MaxAllowedFrameQP hold, also when coded again", 20, 30);
    nver_control due = { .rate = 4e6, .pixels = 6e6, .limit = { { 6e6, 1 } }, .interval = 30 }, other;
    for (int i = 0; i < 30; i++) { const int qp = nver_next_qp(&due, i / 30., 0); nver_coded(&due, qp, 4e6 * (i ? 1 : 10) * exp2(-qp / 6.), 0, !i, false); }
    other = due; other.interval = 0; const int key_qp = nver_next_qp(&due, 1, 0), plain = nver_next_qp(&other, 1, 0);
    check(key_qp > plain, "under a hard limit a key picture that is due gets a QP of its own", key_qp, plain);
    filler(NVEQ_H264); filler(NVEQ_HEVC);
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
