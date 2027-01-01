// AverageBitRate and DataRateLimits for the NVENC libraries' H.264 and HEVC encoders.
//
// The libraries accept AverageBitRate and encode at a constant QP of 23 ("rate control not built"): 2, 8 and 20 Mbit/s gave the
// same file. They do read their QP for every picture, from the Quality property, and encode() returns after the picture was
// handed to VideoToolbox. So the QP can be steered from outside: this wraps each encoder, notes the size of every picture and
// sets Quality before the next one. Engine, submission and the one-session-per-process rule stay the library's own.
//
// More than one session in a process: a library holds one engine in its static variables and refuses a second StartSession. That
// stays so. A session it refuses is offered to the copies of the library beside it (libnvenc_h264.2.dylib, .3.dylib; written by
// custom/nvenc_sessions.py), each with variables, an RM client and an engine of its own, as another process would have. Without
// copies, or when all are in use, the session is refused as before. NVMTL_NVENC_SESSIONS=1 leaves the copies alone.
//
// Without AverageBitRate nothing is steered (QP 23, or the client's Quality). NVMTL_NO_ENCODER_RATE hands out the library's
// encoders unwrapped. Included by NVMTLEncoderQuery.m, which has the class tables.
#include <math.h>
#include <mach/mach.h>
#include <mach-o/getsect.h>

enum { NVER_RING = 512, NVER_QP_MIN = 10, NVER_QP_MAX = 51, NVER_QP_DEFAULT = 23 };
typedef struct {
    // settings
    double rate;                       // AverageBitRate, bit/s; 0 = constant QP
    double limit_bits, limit_seconds;  // DataRateLimits' first pair; 0 = none
    double fps, pixels;
    // state
    double complexity;                 // bits of a predicted picture * 2^(QP/6), smoothed
    double balance;                    // bits above what the rate allowed so far
    double time, qp;
    bool started, predicted;           // a picture was coded; `complexity` comes from a predicted picture
    struct { double time, bits; } ring[NVER_RING];
    unsigned head, count;
} nver_control;

static double nver_clamp(double v, double lo, double hi) { return v < lo ? lo : v > hi ? hi : v; }
static void nver_reset(nver_control *c) { c->balance = 0; c->head = c->count = 0; }

// The QP for a picture shown at `now` (seconds; NaN = unknown) for `duration` (<= 0 = unknown).
static int nver_next_qp(nver_control *c, double now, double duration)
{
    double step = c->started && isfinite(now) ? now - c->time : duration;
    if (!(step > 0 && step < 10)) step = duration > 0 && duration < 10 ? duration : 1 / (c->fps > 0 ? c->fps : 30);
    if (c->started) {
        // the time since the last picture earns bits; at most half a second's worth is saved up
        c->balance = fmax(c->balance - c->rate * step, -c->rate / 2);
        c->time = isfinite(now) ? now : c->time + step;
    } else c->time = isfinite(now) ? now : 0;
    // what this picture may cost: its own time, minus the debt spread over the next second
    const double own = c->rate * nver_clamp(step, 1. / 240, .25);
    double budget = own * nver_clamp(1 - c->balance / c->rate, .1, 1.5);
    if (!c->started) {
        budget = own * 6;                                       // a first intra picture, worth about six predicted ones
        c->complexity = c->pixels * 7;                          // half a bit per pixel at QP 23
    }
    if (c->limit_bits > 0) {
        double used = 0;
        for (unsigned i = 0; i < c->count; i++) {
            const unsigned k = (c->head + NVER_RING - 1 - i) % NVER_RING;
            if (c->ring[k].time <= c->time - c->limit_seconds) break;
            used += c->ring[k].bits;
        }
        budget = fmin(budget, fmax(c->limit_bits - used, own * .05));
    }
    double qp = 6 * log2(fmax(c->complexity, 1) / fmax(budget, 1));
    // steady picture to picture, faster while a debt is open
    if (c->predicted) qp = nver_clamp(qp, c->qp - 2, c->qp + (c->balance > c->rate / 4 || c->limit_bits > 0 ? 8 : 3));
    c->qp = nver_clamp(qp, NVER_QP_MIN, NVER_QP_MAX);
    return (int)lround(c->qp);
}
static void nver_coded(nver_control *c, int qp, double bits, bool key)
{
    if (!(bits > 0)) return;
    c->balance += bits;
    c->ring[c->head].time = c->time; c->ring[c->head].bits = bits;
    c->head = (c->head + 1) % NVER_RING;
    if (c->count < NVER_RING) c->count++;
    const double measured = bits * exp2(qp / 6.);
    // an intra picture says little about the next predicted one: it only replaces the guess before the first of those
    if (!key) { c->complexity = c->predicted ? c->complexity * .5 + measured * .5 : measured; c->predicted = true; }
    else if (!c->predicted) c->complexity = measured / 4;
    c->started = true;
}

typedef struct { nveq_object library; int codec; double quality; nver_control c; } nver_encoder;   // `library` first, as nveq_library_encoder reads it
typedef struct { double bits; bool key; } nver_picture;
static __thread nver_picture *nver_out;
static OSStatus (*nver_emit)(void *, void *, OSStatus, uint32_t, CMSampleBufferRef);
static size_t (*nver_sample_size)(CMSampleBufferRef);                      // CoreMedia's; the plugin does not link it
static CFArrayRef (*nver_sample_attachments)(CMSampleBufferRef, Boolean);
static OSStatus nver_emit_noted(void *session, void *frame, OSStatus status, uint32_t flags, CMSampleBufferRef sample)
{
    if (nver_out && !status && sample) {
        nver_out->bits = 8. * (double)nver_sample_size(sample);
        CFArrayRef a = nver_sample_attachments(sample, false);
        CFTypeRef late = a && CFArrayGetCount(a) ? CFDictionaryGetValue(CFArrayGetValueAtIndex(a, 0), CFSTR("NotSync")) : NULL;
        nver_out->key = late != kCFBooleanTrue;
    }
    return nver_emit(session, frame, status, flags, sample);
}
// Route the library's own call of VTEncoderSessionEmitEncodedFrame through the function above: its one pointer in __got.
static bool nver_note_sizes(const void *factory)
{
    Dl_info d;
    nver_emit = dlsym(RTLD_DEFAULT, "VTEncoderSessionEmitEncodedFrame");
    nver_sample_size = dlsym(RTLD_DEFAULT, "CMSampleBufferGetTotalSampleSize");
    nver_sample_attachments = dlsym(RTLD_DEFAULT, "CMSampleBufferGetSampleAttachmentsArray");
    if (!nver_emit || !nver_sample_size || !nver_sample_attachments || !dladdr(factory, &d)) return false;
    static const char *const segments[] = { "__DATA_CONST", "__DATA" };
    for (int i = 0; i < 2; i++) {
        unsigned long size = 0;
        void **got = (void **)getsectiondata((const struct mach_header_64 *)d.dli_fbase, segments[i], "__got", &size);
        for (unsigned long k = 0; got && k < size / sizeof *got; k++) {
            if (got[k] == (void *)nver_emit_noted) return true;
            if (got[k] != (void *)nver_emit) continue;
            const vm_address_t page = (vm_address_t)&got[k] & ~(vm_address_t)(vm_page_size - 1);
            if (vm_protect(mach_task_self(), page, vm_page_size, false, VM_PROT_READ | VM_PROT_WRITE | VM_PROT_COPY)) return false;
            __atomic_store_n(&got[k], (void *)nver_emit_noted, __ATOMIC_RELEASE);
            vm_protect(mach_task_self(), page, vm_page_size, false, VM_PROT_READ | (i ? VM_PROT_WRITE : 0));
            return true;
        }
    }
    return false;
}

static double nver_number(CFTypeRef v)
{
    double d = 0;
    return v && CFGetTypeID(v) == CFNumberGetTypeID() && CFNumberGetValue(v, kCFNumberDoubleType, &d) && isfinite(d) ? d : -1;
}
static OSStatus nver_library_quality(nver_encoder *s, double q)
{
    CFNumberRef n = CFNumberCreate(NULL, kCFNumberDoubleType, &q);
    const OSStatus st = gEQ.vtable(s->library)->base->set_property(s->library, CFSTR("Quality"), n);
    CFRelease(n);
    return st;
}
static double nver_quality_for_qp(int qp) { return (NVER_QP_MAX - qp) / 41.; }   // the library: QP = (int)(51 - 41 * Quality + 0.5)

static OSStatus nver_set_property(nveq_object o, CFStringRef key, CFTypeRef value)
{
    nver_encoder *s = gEQ.storage(o);
    const double n = nver_number(value);
    if (CFEqual(key, CFSTR("DataRateLimits"))) {
        double bytes = 0, seconds = 0;
        if (value && CFGetTypeID(value) != CFArrayGetTypeID()) return -12902 /* kVTParameterErr */;
        if (value && CFArrayGetCount(value) >= 2) {
            bytes = nver_number(CFArrayGetValueAtIndex(value, 0)); seconds = nver_number(CFArrayGetValueAtIndex(value, 1));
            if (!(bytes > 0 && seconds > 0)) return -12902 /* kVTParameterErr */;
        }
        s->c.limit_bits = bytes * 8; s->c.limit_seconds = seconds;
        return noErr;
    }
    const OSStatus st = gEQ.vtable(s->library)->base->set_property(s->library, key, value);
    if (st) return st;
    if (CFEqual(key, CFSTR("AverageBitRate"))) {
        const double rate = n > 0 ? n : 0;
        if (rate != s->c.rate) nver_reset(&s->c);
        if (!rate && s->c.rate) nver_library_quality(s, s->quality);   // back to constant QP
        s->c.rate = rate;
    } else if (CFEqual(key, CFSTR("Quality")) && n >= 0) s->quality = n;
    else if (CFEqual(key, CFSTR("ExpectedFrameRate"))) s->c.fps = n > 0 ? n : 0;
    return noErr;
}
static OSStatus nver_copy_property(nveq_object o, CFStringRef key, CFAllocatorRef a, void *out)
{
    nver_encoder *s = gEQ.storage(o);
    if (out && CFEqual(key, CFSTR("AverageBitRate")) && s->c.rate > 0) {
        const int64_t r = (int64_t)s->c.rate;
        *(CFTypeRef *)out = CFNumberCreate(a, kCFNumberSInt64Type, &r);
        return noErr;
    }
    if (out && CFEqual(key, CFSTR("DataRateLimits")) && s->c.limit_bits > 0) {
        *(CFTypeRef *)out = CFBridgingRetain(@[ @((int64_t)(s->c.limit_bits / 8)), @(s->c.limit_seconds) ]);
        return noErr;
    }
    if (out && CFEqual(key, CFSTR("Quality")) && s->c.rate > 0) {      // not the value of the last picture
        *(CFTypeRef *)out = CFNumberCreate(a, kCFNumberDoubleType, &s->quality);
        return noErr;
    }
    if (out && CFEqual(key, CFSTR("AllowFrameReordering"))) {           // the libraries code no B pictures, whatever was allowed: FFmpeg
        *(CFTypeRef *)out = CFRetain(kCFBooleanFalse);                  // asks, and otherwise wants a decode time on every picture
        return noErr;
    }
    return gEQ.vtable(s->library)->base->copy_property(s->library, key, a, out);
}
static OSStatus nver_copy_supported(nveq_object o, CFDictionaryRef *out)
{
    nveq_object e = nveq_library_encoder(o);
    const OSStatus st = gEQ.vtable(e)->encoder->copy_supported(e, out);
    if (st || !out || !*out || CFDictionaryContainsKey(*out, CFSTR("DataRateLimits"))) return st;
    NSMutableDictionary *d = [(__bridge NSDictionary *)*out mutableCopy];
    d[@"DataRateLimits"] = @{ @"PropertyReadWriteStatus": @"ReadWrite", @"ShouldBeSerialized": @YES };
    CFRelease(*out);
    *out = CFBridgingRetain(d);
    return noErr;
}
enum { NVER_IMAGES = 3, NVER_REFUSED = -12908 /* kVTCouldNotFindVideoEncoderErr: the library's answer to a second session */ };
// The factory of copy `i` (1...) of the library, or NULL.
static nveq_factory nver_image(int codec, int i)
{
    static nveq_factory found[NVEQ_CODECS][NVER_IMAGES];
    static dispatch_once_t once[NVEQ_CODECS][NVER_IMAGES];
    dispatch_once(&once[codec][i], ^{
        const char *limit = getenv("NVMTL_NVENC_SESSIONS");
        Dl_info d;
        char path[1200];
        if ((limit && atoi(limit) <= i) || !dladdr((const void *)gEQ.library[codec], &d) || !d.dli_fname || !d.dli_sname) return;
        const size_t length = strlen(d.dli_fname), tail = strlen(".dylib");
        if (length > 1100 || length < tail || strcmp(d.dli_fname + length - tail, ".dylib")) return;
        snprintf(path, sizeof path, "%.*s.%d.dylib", (int)(length - tail), d.dli_fname, i + 1);
        void *h = dlopen(path, RTLD_NOW | RTLD_LOCAL);
        void *f = h ? dlsym(h, d.dli_sname) : NULL;
        if (f && f != (void *)gEQ.library[codec] && nver_note_sizes(f)) found[codec][i] = (nveq_factory)f;
    });
    return found[codec][i];
}
static OSStatus nver_start(nveq_object o, void *session, CMVideoDimensions size)
{
    nver_encoder *s = gEQ.storage(o);
    s->c.pixels = (double)size.width * size.height;
    s->c.started = s->c.predicted = false;
    nver_reset(&s->c);
    OSStatus st = gEQ.vtable(s->library)->encoder->start(s->library, session, size);
    for (int i = 1; st == NVER_REFUSED && i < NVER_IMAGES; i++) {
        nveq_factory f = nver_image(s->codec, i);
        nveq_object e = NULL;
        if (!f || f(s->codec == NVEQ_HEVC ? 'hvc1' : 'avc1', NULL, &e) || !e) continue;
        if (gEQ.vtable(e)->encoder->start(e, session, size)) { CFRelease((CFTypeRef)e); continue; }
        CFRelease((CFTypeRef)s->library);      // VideoToolbox starts an encoder before it sets any property on it: nothing to carry over
        s->library = e;
        st = noErr;
    }
    return st;
}
static double nver_seconds(CMTime t, double otherwise) { return CMTIME_IS_NUMERIC(t) && t.timescale > 0 ? (double)t.value / t.timescale : otherwise; }
static OSStatus nver_encode(nveq_object o, void *frame, CVImageBufferRef image, CMTime pts, CMTime duration, CFDictionaryRef options, uint32_t *info)
{
    nver_encoder *s = gEQ.storage(o);
    const nveq_encoder_class *lib = gEQ.vtable(s->library)->encoder;
    if (!(s->c.rate > 0)) return lib->encode(s->library, frame, image, pts, duration, options, info);
    const int qp = nver_next_qp(&s->c, nver_seconds(pts, NAN), nver_seconds(duration, 0));
    nver_library_quality(s, nver_quality_for_qp(qp));
    nver_picture p = { 0, false }, *before = nver_out;
    nver_out = &p;
    const OSStatus st = lib->encode(s->library, frame, image, pts, duration, options, info);
    nver_out = before;
    nver_coded(&s->c, qp, p.bits, p.key);
    return st;
}
static OSStatus nver_complete(nveq_object o, CMTime until) { nveq_object e = nveq_library_encoder(o); return gEQ.vtable(e)->encoder->complete(e, until); }
static OSStatus nver_invalidate(nveq_object o)
{
    nveq_object e = nveq_library_encoder(o);
    const nveq_base_class *b = e ? gEQ.vtable(e)->base : NULL;
    return b && b->invalidate ? b->invalidate(e) : noErr;
}
static CFStringRef nver_describe(nveq_object o) { nveq_object e = nveq_library_encoder(o); return gEQ.vtable(e)->base->describe(e); }

static const struct { uint32_t pad; nveq_base_class c; } __attribute__((aligned(8))) nver_base = { 0, {
    .version = 1, .storage = sizeof(nver_encoder), .invalidate = nver_invalidate, .finalize = nveq_finalize,
    .describe = nver_describe, .copy_property = nver_copy_property, .set_property = nver_set_property } };
static const struct { uint32_t pad; nveq_encoder_class c; } __attribute__((aligned(8))) nver_encoder_table = { 0, {
    .version = 1, .start = nver_start, .encode = nver_encode, .complete = nver_complete, .copy_supported = nver_copy_supported } };
static const nveq_vtable nver_table = { NULL, &nver_base.c, &nver_encoder_table.c };

// Wraps the library's encoder `*o`. Anything that cannot be set up leaves it as it is.
static void nver_wrap(int codec, CFAllocatorRef a, nveq_object *o)
{
    static bool noted[NVEQ_CODECS];
    static dispatch_once_t once[NVEQ_CODECS];
    dispatch_once(&once[codec], ^{ noted[codec] = !getenv("NVMTL_NO_ENCODER_RATE") && nver_note_sizes((const void *)gEQ.library[codec]); });
    nveq_object w = NULL;
    if (!noted[codec] || gEQ.derive(a, &nver_table, gEQ.class_id(), &w) || !w) return;
    nver_encoder *s = gEQ.storage(w);
    *s = (nver_encoder){ .library = *o, .codec = codec, .quality = nver_quality_for_qp(NVER_QP_DEFAULT) };
    *o = w;
}
