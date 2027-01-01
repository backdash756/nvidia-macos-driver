#!/usr/bin/env python3
"""NVMTLEncoderQuery: a property query is answered while the one encode session of the process is open.

Compiles plugin/NVMTLEncoderQuery.m against stand-ins for VideoToolbox's two functions and for the encoder library, which
has one engine per process as NVENC's has. CoreMedia's object system and VideoToolbox's encoder class are the real ones."""
import pathlib, subprocess, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]
HARNESS = r'''
#import <Foundation/Foundation.h>
#include <dlfcn.h>
#include <stdbool.h>
#include "NVMTLEncoderQuery.m"
#define EXPORT __attribute__((visibility("default"), noinline, used))
static int engines, alive, failed; static nveq_factory registered; static nveq_object open_encoder;
typedef struct { bool engine; int quality; } lib;
static lib *L(nveq_object o) { return gEQ.storage(o); }
static OSStatus l_start(nveq_object o, void *s, CMVideoDimensions d) { if (engines) return -12908; engines++; L(o)->engine = true; return 0; }
static OSStatus l_encode(nveq_object o, void *f, CVImageBufferRef i, CMTime p, CMTime d, CFDictionaryRef x, uint32_t *n) { return L(o)->engine ? 0 : -1; }
static OSStatus l_complete(nveq_object o, CMTime t) { return 0; }
static OSStatus l_supported(nveq_object o, CFDictionaryRef *out) { *out = CFBridgingRetain(@{@"Quality": @{}, @"RealTime": @{}}); return 0; }
static OSStatus l_copy(nveq_object o, CFStringRef k, CFAllocatorRef a, void *out) { *(CFTypeRef *)out = CFBridgingRetain(@(L(o)->quality)); return 0; }
static OSStatus l_set(nveq_object o, CFStringRef k, CFTypeRef v) { L(o)->quality = [(__bridge NSNumber *)v intValue]; return 0; }
static OSStatus l_invalidate(nveq_object o) { return 0; }
static void l_finalize(nveq_object o) { alive--; if (L(o)->engine) engines--; }
static CFStringRef l_describe(nveq_object o) { return CFSTR("library"); }
static const struct { uint32_t pad; nveq_base_class c; } __attribute__((aligned(8))) lb = {0, {.version = 1, .storage = sizeof(lib), .invalidate = l_invalidate, .finalize = l_finalize, .describe = l_describe, .copy_property = l_copy, .set_property = l_set}};
static const struct { uint32_t pad; nveq_encoder_class c; } __attribute__((aligned(8))) le = {0, {.version = 1, .start = l_start, .encode = l_encode, .complete = l_complete, .copy_supported = l_supported}};
static const nveq_vtable lv = {NULL, &lb.c, &le.c};
static OSStatus library(uint32_t type, CFAllocatorRef a, nveq_object *out) { OSStatus r = gEQ.derive(a, &lv, gEQ.class_id(), out); if (!r) { alive++; *L(*out) = (lib){0}; } return r; }
EXPORT OSStatus VTCompressionSessionCreate(nveq_object *out) {
    nveq_object o = NULL; OSStatus r = registered('avc1', NULL, &o);
    if (!r) r = gEQ.vtable(o)->encoder->start(o, NULL, (CMVideoDimensions){64, 64});
    if (r) { if (o) CFRelease((CFTypeRef)o); return r; }
    *out = o; return 0;
}
// the library's two properties and NVMTLEncoderRate.m's seven
static bool all_properties(CFDictionaryRef d) {
    const CFStringRef k[] = { CFSTR("Quality"), CFSTR("RealTime"), CFSTR("DataRateLimits"), CFSTR("ConstantBitRate"), CFSTR("VariableBitRate"), CFSTR("VBVMaxBitRate"), CFSTR("VBVBufferDuration"), CFSTR("MinAllowedFrameQP"), CFSTR("MaxAllowedFrameQP") };
    for (int i = 0; i < 9; i++) if (!d || !CFDictionaryContainsKey(d, k[i])) return false;
    return CFDictionaryGetCount(d) == 9;
}
static int query_encode, query_quality;
EXPORT OSStatus VTCopySupportedPropertyDictionaryForEncoder(CFDictionaryRef *d) {
    nveq_object o = NULL; OSStatus r = VTCompressionSessionCreate(&o); if (r) return r;
    const nveq_vtable *v = gEQ.vtable(o); uint32_t n = 0; CFTypeRef q = NULL;
    query_encode = v->encoder->encode(o, NULL, NULL, kCMTimeZero, kCMTimeZero, NULL, &n);
    v->base->set_property(o, CFSTR("Quality"), (__bridge CFTypeRef)@7); v->base->copy_property(o, CFSTR("Quality"), NULL, &q);
    query_quality = [(NSNumber *)CFBridgingRelease(q) intValue];
    r = v->encoder->copy_supported(o, d); CFRelease((CFTypeRef)o); return r;
}
static __attribute__((noinline)) OSStatus between(nveq_object *o) { OSStatus r = VTCompressionSessionCreate(o); __asm__ volatile(""); return r; }
static void check(const char *what, bool ok) { printf("%s %s\n", ok ? "ok  " : "FAIL", what); if (!ok) failed++; }
int main(int argc, char **argv) { @autoreleasepool {
    const bool off = getenv("NVMTL_NO_ENCODER_QUERY_FIX") != NULL;
    registered = nvmtl_encoder_query_factory(library, false);
    if (off) {   // the library's factory as it is: the plumbing below is still needed by the stand-ins
        check("the switch registers the library's own factory", (void *)registered == (void *)library);
        unsetenv("NVMTL_NO_ENCODER_QUERY_FIX"); nvmtl_encoder_query_factory(library, false);
    } else check("another factory is registered", (void *)registered == (void *)nveq_create_h264 && nvmtl_encoder_query_factory(library, true) == (void *)nveq_create_hevc);
    check("no library, no factory", nvmtl_encoder_query_factory(NULL, false) == NULL);
    CFDictionaryRef d = NULL; OSStatus r = VTCopySupportedPropertyDictionaryForEncoder(&d);
    check("a query before any session", !r && d && (off ? CFDictionaryGetCount(d) == 2 : all_properties(d)) && !alive && !engines); if (d) CFRelease(d);
    if (!off) check("  it never encodes, and its properties are the library's", query_encode == NVEQ_NO_SESSION && query_quality == 7);
    check("a session gets the library's encoder and the engine", !between(&open_encoder) && gEQ.vtable(open_encoder) == &lv && engines == 1);
    for (int i = 0; i < 3; i++) { d = NULL; r = VTCopySupportedPropertyDictionaryForEncoder(&d);
        check(off ? "switched off: a query during the session fails as before" : "a query during the session", off ? r == -12908 : !r && d && all_properties(d)); if (d) CFRelease(d); }
    check("  it leaves the session and its engine alone", engines == 1 && alive == 1);
    nveq_object second = NULL; check("a real second session is refused", between(&second) == -12908 && alive == 1);
    uint32_t n = 0; check("  and the first still encodes", !gEQ.vtable(open_encoder)->encoder->encode(open_encoder, NULL, NULL, kCMTimeZero, kCMTimeZero, NULL, &n));
    CFRelease((CFTypeRef)open_encoder); check("everything is released", !alive && !engines);
    check("a session after that", !between(&second)); CFRelease((CFTypeRef)second);
    return failed != 0;
} }
'''
with tempfile.TemporaryDirectory() as t:
    src = pathlib.Path(t) / "q.m"; src.write_text(HARNESS)
    subprocess.run(["clang", "-arch", "x86_64", "-O1", "-fobjc-arc", "-w", "-I", str(ROOT / "plugin"), str(src), "-framework", "Foundation",
                    "-framework", "CoreMedia", "-framework", "CoreVideo", "-framework", "VideoToolbox", "-o", t + "/q"], check=True)
    bad = 0
    for env in ({}, {"NVMTL_NO_ENCODER_QUERY_FIX": "1"}):
        r = subprocess.run([t + "/q"], env=env, capture_output=True, text=True, timeout=40)
        print(r.stdout, r.stderr, sep="", end=""); bad |= r.returncode
m = (ROOT / "plugin/NVMTLDevice.m").read_text()
for codec in ("avc1', (__bridge CFDictionaryRef)info, nvmtl_encoder_query_factory(fac, false)", "hvc1', (__bridge CFDictionaryRef)info, nvmtl_encoder_query_factory(fac, true)"):
    ok = codec in m; print("ok  " if ok else "FAIL", "registered for", codec[:4]); bad |= not ok
sys.exit(1 if bad else 0)
