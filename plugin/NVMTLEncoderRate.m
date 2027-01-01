// The rate properties for the NVENC libraries' H.264 and HEVC encoders: AverageBitRate, DataRateLimits, ConstantBitRate,
// VariableBitRate with VBVMaxBitRate and VBVBufferDuration, MinAllowedFrameQP and MaxAllowedFrameQP.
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
// The size of a picture is only known once it is coded, and after quiet pictures a cut costs many times what was expected: 10 Mbit
// for one picture at 4 Mbit/s and a limit of 5 Mbit per second. So a picture is held back until its size is seen, and one that is
// far too large is coded again with a higher QP, as a key picture: that makes the library forget the references the discarded one left.
// ConstantBitRate fills what a picture leaves unused with a filler NAL unit, as VideoToolbox describes it.
//
// Without a rate nothing is steered (QP 23, or the client's Quality). NVMTL_NO_ENCODER_RATE hands out the library's
// encoders unwrapped. Included by NVMTLEncoderQuery.m, which has the class tables.
#include <math.h>
#include <mach/mach.h>
#include <mach-o/getsect.h>

enum { NVER_RING = 2048, NVER_LIMITS = 4, NVER_TRIES = 3, NVER_QP_MIN = 10, NVER_QP_MAX = 51, NVER_QP_DEFAULT = 23 };
typedef struct {
    // settings
    enum { NVER_AVERAGE, NVER_CONSTANT, NVER_VARIABLE } mode;   // the property that set `rate`
    double rate;                       // bit/s; 0 = constant QP
    struct { double bits, seconds; } limit[NVER_LIMITS];        // DataRateLimits; the first with bits 0 ends them
    double peak, buffer;               // VBVMaxBitRate (bit/s) and VBVBufferDuration (seconds); 0 = not set
    double fps, pixels;
    int qp_low, qp_high;               // MinAllowedFrameQP, MaxAllowedFrameQP; 0 = not set
    // state
    double complexity;                 // bits of a predicted picture * 2^(QP/6), smoothed
    double key_cost;                   // the same of the last key picture
    double balance;                    // bits above what the rate allowed so far
    double filled;                     // bits in a buffer that empties at `peak`
    double time, qp, step;             // step: the time since the last picture
    int interval, since;               // MaxKeyFrameInterval (0 = not set), pictures since the last key picture
    bool started, predicted;           // a picture was coded; `complexity` comes from a predicted picture
    struct { double time, bits; } ring[NVER_RING];
    unsigned head, count;
} nver_control;

static double nver_clamp(double v, double lo, double hi) { return v < lo ? lo : v > hi ? hi : v; }
static void nver_reset(nver_control *c) { c->balance = c->filled = 0; c->head = c->count = 0; }
static int nver_qp_high(const nver_control *c) { return c->qp_high ? (int)nver_clamp(c->qp_high, NVER_QP_MIN, NVER_QP_MAX) : NVER_QP_MAX; }
static int nver_qp_low(const nver_control *c) { return (int)nver_clamp(c->qp_low, NVER_QP_MIN, nver_qp_high(c)); }
static int nver_allowed_qp(const nver_control *c, int qp) { return (int)nver_clamp(qp, nver_qp_low(c), nver_qp_high(c)); }
static const double NVER_SPARE = .04;
static double nver_buffer(const nver_control *c) { return c->buffer > 0 ? c->buffer : 2.5; }     // VideoToolbox's default
// The smallest of the hard limits themselves.
static double nver_hard(const nver_control *c)
{
    double hard = INFINITY;
    for (int l = 0; l < NVER_LIMITS && c->limit[l].bits > 0; l++) hard = fmin(hard, c->limit[l].bits);
    if (c->mode != NVER_AVERAGE) hard = fmin(hard, (c->mode == NVER_CONSTANT ? c->rate : c->peak > 0 ? c->peak : INFINITY) * nver_buffer(c));
    return hard;
}
// The bits DataRateLimits and the VBV buffer leave for a picture at c->time. Hard: INFINITY without either.
static double nver_room(const nver_control *c)
{
    double room = INFINITY;
    for (int l = 0; l < NVER_LIMITS && c->limit[l].bits > 0; l++) {
        double used = 0;
        for (unsigned i = 0; i < c->count; i++) {
            const unsigned k = (c->head + NVER_RING - 1 - i) % NVER_RING;
            if (c->ring[k].time <= c->time - c->limit[l].seconds + 1e-6) break;
            used += c->ring[k].bits;
        }
        room = fmin(room, c->limit[l].bits - used);
    }
    if (c->mode == NVER_VARIABLE && c->peak > 0) room = fmin(room, c->peak * nver_buffer(c) - c->filled);
    if (c->mode == NVER_CONSTANT) room = fmin(room, c->rate * nver_buffer(c) - c->balance);
    return fmax(room, 0);
}
// The most a picture may cost before it is coded again: the room above, and of the rate alone half a second's worth, or three pictures'.
static double nver_most(const nver_control *c) { return fmin(nver_room(c), c->rate * fmax(c->mode == NVER_VARIABLE ? 1 : .5, 3 * c->step)); }

// The QP for a picture shown at `now` (seconds; NaN = unknown) for `duration` (<= 0 = unknown).
static int nver_next_qp(nver_control *c, double now, double duration)
{
    double step = c->started && isfinite(now) ? now - c->time : duration;
    if (!(step > 0 && step < 10)) step = duration > 0 && duration < 10 ? duration : 1 / (c->fps > 0 ? c->fps : 30);
    if (c->started) {
        // the time since the last picture earns bits; at most half a second's worth is saved up
        // (none at a constant rate: what was not used was filled up)
        c->balance = fmax(c->balance - c->rate * step, c->mode == NVER_CONSTANT ? 0 : -c->rate / 2);
        c->filled = fmax(c->filled - c->peak * step, 0);
        c->time = isfinite(now) ? now : c->time + step;
    } else c->time = isfinite(now) ? now : 0;
    c->step = step;
    // what this picture may cost: its own time, minus the debt spread over the next second (four at a variable rate)
    const double own = c->rate * nver_clamp(step, 1. / 240, .25);
    double budget = own * nver_clamp(1 - c->balance / (c->rate * (c->mode == NVER_VARIABLE ? 4 : 1)), .1, 1.5);
    if (!c->started) {
        budget = own * 6;                                       // a first intra picture, worth about six predicted ones
        c->complexity = c->pixels * 7;                          // half a bit per pixel at QP 23
    }
    const double room = nver_room(c);
    const bool limited = isfinite(room);
    // never all of it, or the next ones, which cost something at any QP, go over
    if (limited) budget = fmin(budget, fmax((room - NVER_SPARE * nver_hard(c)) * .4, own * .02));
    double qp = 6 * log2(fmax(c->complexity, 1) / fmax(budget, 1));
    // steady picture to picture, faster while a debt is open
    if (c->predicted) qp = nver_clamp(qp, c->qp - 2, c->qp + (c->balance > c->rate / 4 || limited ? 8 : 3));
    // under a hard limit a key picture that is due is paid for as one: coded at the QP of the others it would leave them nothing
    if (limited && c->interval > 1 && c->since >= c->interval && c->key_cost > 0)
        qp = fmax(qp, fmin(6 * log2(c->key_cost / fmax((room - NVER_SPARE * nver_hard(c)) * .4, 1)), c->qp + 8));
    c->qp = nver_clamp(qp, nver_qp_low(c), nver_qp_high(c));
    return (int)lround(c->qp);
}
// The QP to code a picture again with that cost `bits` at `qp`; `qp` itself when it is to stay. Two thirds of the most are aimed at.
static int nver_again_qp(const nver_control *c, int qp, double bits, bool key)
{
    const double most = nver_most(c);
    if (!(bits > most)) return qp;
    const int higher = nver_allowed_qp(c, qp + (int)ceil(6 * log2(bits / fmax(most * .67, 1))));
    if (higher < qp + 3) return qp;
    // No other scene, only dearer than hoped for: then the last key picture tells what this one would cost as one
    const bool expected = !key && c->predicted && bits < 2.5 * c->complexity * exp2(-qp / 6.);
    return expected && c->key_cost * exp2(-higher / 6.) > bits * .8 ? qp : higher;
}
// What a picture of `bits` needs in filling at a constant rate, in bits.
static double nver_fill(const nver_control *c, double bits) { return c->mode == NVER_CONSTANT ? fmax(c->rate * c->step - c->balance - bits, 0) : 0; }
// A picture was coded with `bits`, and `fill` bits were added to it. `again`: after a first try that was far too large.
static void nver_coded(nver_control *c, int qp, double bits, double fill, bool key, bool again)
{
    if (!(bits > 0)) return;
    c->balance += bits + fill;
    c->filled += bits + fill;
    c->qp = qp;                                                 // more than asked for where it was coded again
    c->ring[c->head].time = c->time; c->ring[c->head].bits = bits + fill;
    c->head = (c->head + 1) % NVER_RING;
    if (c->count < NVER_RING) c->count++;
    const double measured = bits * exp2(qp / 6.);
    if (key) c->key_cost = measured;
    c->since = key ? 1 : c->since + 1;
    // an intra picture says little about the next predicted one: it only replaces the guess before the first of those
    // (coded again: another scene, and what is known of the last one would only bring the next one here as well)
    if (key && again) { c->complexity = measured * .7; c->predicted = true; }
    else if (!key) { c->complexity = c->predicted ? c->complexity * .5 + measured * .5 : measured; c->predicted = true; }
    else if (!c->predicted) c->complexity = measured / 4;
    c->started = true;
}

typedef struct { nveq_object library; int codec; double quality; nver_control c; } nver_encoder;   // `library` first, as nveq_library_encoder reads it
typedef struct { double bits; bool key, second; int qp; void *session, *frame; uint32_t flags; CMSampleBufferRef sample; } nver_picture;
static __thread nver_picture *nver_out;
static OSStatus (*nver_emit)(void *, void *, OSStatus, uint32_t, CMSampleBufferRef);
static size_t (*nver_sample_size)(CMSampleBufferRef);                      // CoreMedia's; the plugin does not link it
static CFArrayRef (*nver_sample_attachments)(CMSampleBufferRef, Boolean);
static const CFStringRef *nver_force_key;                                  // kVTEncodeFrameOptionKey_ForceKeyFrame
static OSStatus nver_emit_noted(void *session, void *frame, OSStatus status, uint32_t flags, CMSampleBufferRef sample)
{
    if (nver_out && nver_out->second && (status || !sample)) return noErr;   // coded again in vain: the first one goes out
    if (nver_out && !status && sample) {
        nver_out->bits = 8. * (double)nver_sample_size(sample);
        CFArrayRef a = nver_sample_attachments(sample, false);
        CFTypeRef late = a && CFArrayGetCount(a) ? CFDictionaryGetValue(CFArrayGetValueAtIndex(a, 0), CFSTR("NotSync")) : NULL;
        nver_out->key = late != kCFBooleanTrue;
        if (!nver_out->sample) {                                            // held until nver_encode has seen its size
            nver_out->session = session; nver_out->frame = frame; nver_out->flags = flags;
            nver_out->sample = (CMSampleBufferRef)CFRetain(sample);
            return noErr;
        }
    }
    return nver_emit(session, frame, status, flags, sample);
}
static void nver_copy_entry(const void *k, const void *v, void *to) { CFDictionarySetValue(to, k, v); }
// CoreMedia's again, for the filling
static struct {
    CMBlockBufferRef (*data)(CMSampleBufferRef);
    CMFormatDescriptionRef (*format)(CMSampleBufferRef);
    OSStatus (*timing)(CMSampleBufferRef, CMItemIndex, CMSampleTimingInfo *);
    OSStatus (*make)(CFAllocatorRef, CMBlockBufferRef, CMFormatDescriptionRef, CMItemCount, CMItemCount, const CMSampleTimingInfo *, CMItemCount, const size_t *, CMSampleBufferRef *);
    OSStatus (*block)(CFAllocatorRef, uint32_t, CMBlockBufferFlags, CMBlockBufferRef *);
    OSStatus (*refer)(CMBlockBufferRef, CMBlockBufferRef, size_t, size_t, CMBlockBufferFlags);
    OSStatus (*memory)(CMBlockBufferRef, void *, size_t, CFAllocatorRef, const CMBlockBufferCustomBlockSource *, size_t, size_t, CMBlockBufferFlags);
    void (*propagate)(CMAttachmentBearerRef, CMAttachmentBearerRef);
    OSStatus (*h264)(CMFormatDescriptionRef, size_t, const uint8_t **, size_t *, size_t *, int *), (*hevc)(CMFormatDescriptionRef, size_t, const uint8_t **, size_t *, size_t *, int *);
    bool ok;
} nver_cm;
static bool nver_can_fill(void)
{
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        #define NVER_CM(field, name) ((nver_cm.field = dlsym(RTLD_DEFAULT, name)) != NULL)
        nver_cm.ok = NVER_CM(data, "CMSampleBufferGetDataBuffer") & NVER_CM(format, "CMSampleBufferGetFormatDescription") &
            NVER_CM(timing, "CMSampleBufferGetSampleTimingInfo") & NVER_CM(make, "CMSampleBufferCreateReady") & NVER_CM(block, "CMBlockBufferCreateEmpty") &
            NVER_CM(refer, "CMBlockBufferAppendBufferReference") & NVER_CM(memory, "CMBlockBufferAppendMemoryBlock") & NVER_CM(propagate, "CMPropagateAttachments") &
            NVER_CM(h264, "CMVideoFormatDescriptionGetH264ParameterSetAtIndex") & NVER_CM(hevc, "CMVideoFormatDescriptionGetHEVCParameterSetAtIndex");
    });
    return nver_cm.ok;
}
// `sample` with a filler NAL unit of `bytes` (length field included) behind its slices, or NULL.
static CMSampleBufferRef nver_filled(CMSampleBufferRef sample, int codec, size_t bytes)
{
    const size_t head = codec == NVEQ_HEVC ? 2 : 1;
    if (bytes < 4 + head + 1 || bytes > 1 << 28 || !nver_can_fill()) return NULL;
    CMFormatDescriptionRef format = nver_cm.format(sample);
    CMBlockBufferRef data = nver_cm.data(sample), all = NULL;
    CMSampleTimingInfo time;
    int length = 0;
    if (!format || !data || (codec == NVEQ_HEVC ? nver_cm.hevc : nver_cm.h264)(format, 0, NULL, NULL, NULL, &length) || length != 4 || nver_cm.timing(sample, 0, &time)) return NULL;
    uint8_t *p = CFAllocatorAllocate(NULL, (CFIndex)bytes, 0);
    if (!p) return NULL;
    memset(p, 0xff, bytes);                                                 // ff_byte
    const uint32_t big = CFSwapInt32HostToBig((uint32_t)(bytes - 4));
    memcpy(p, &big, 4);
    if (codec == NVEQ_HEVC) { p[4] = 38 << 1; p[5] = 1; } else p[4] = 12;   // FD_NUT, layer 0, temporal id 0; filler data of H.264
    p[bytes - 1] = 0x80;
    CMSampleBufferRef made = NULL;
    const size_t size = nver_sample_size(sample) + bytes;
    if (nver_cm.block(NULL, 2, 0, &all)) { CFAllocatorDeallocate(NULL, p); return NULL; }
    OSStatus st = nver_cm.refer(all, data, 0, 0, 0);
    const OSStatus own = st ? st : nver_cm.memory(all, p, bytes, NULL, NULL, 0, bytes, 0);   // frees it with the buffer
    if (own) CFAllocatorDeallocate(NULL, p);
    else if (!nver_cm.make(NULL, all, format, 1, 1, &time, 1, &size, &made) && made) {
        CFArrayRef from = nver_sample_attachments(sample, false), to = from && CFArrayGetCount(from) ? nver_sample_attachments(made, true) : NULL;
        if (to) CFDictionaryApplyFunction(CFArrayGetValueAtIndex(from, 0), (CFDictionaryApplierFunction)nver_copy_entry, (void *)CFArrayGetValueAtIndex(to, 0));
        nver_cm.propagate(sample, made);
    }
    CFRelease(all);
    return made;
}
// Route the library's own call of VTEncoderSessionEmitEncodedFrame through the function above: its one pointer in __got.
static bool nver_note_sizes(const void *factory)
{
    Dl_info d;
    nver_emit = dlsym(RTLD_DEFAULT, "VTEncoderSessionEmitEncodedFrame");
    nver_sample_size = dlsym(RTLD_DEFAULT, "CMSampleBufferGetTotalSampleSize");
    nver_sample_attachments = dlsym(RTLD_DEFAULT, "CMSampleBufferGetSampleAttachmentsArray");
    nver_force_key = dlsym(RTLD_DEFAULT, "kVTEncodeFrameOptionKey_ForceKeyFrame");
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

static void nver_steady_quality(nver_encoder *s)      // without a rate: the client's Quality, inside the allowed QPs
{
    const int qp = (int)nver_clamp(51 - 41 * s->quality + .5, -1000, 1000), allowed = nver_allowed_qp(&s->c, qp);
    const bool bounded = (s->c.qp_low && allowed > qp) || (s->c.qp_high && allowed < qp);
    nver_library_quality(s, bounded ? nver_quality_for_qp(allowed) : s->quality);
}
static void nver_set_rate(nver_encoder *s, int mode, double rate)
{
    nver_control *c = &s->c;
    if (rate <= 0 && (c->mode != mode || !(c->rate > 0))) return;            // switches off a mode that is not on
    if (rate != c->rate || mode != c->mode) nver_reset(c);
    c->rate = fmax(rate, 0);
    c->mode = mode;
    if (!(rate > 0)) nver_steady_quality(s);                                // back to constant QP
}
static OSStatus nver_set_property(nveq_object o, CFStringRef key, CFTypeRef value)
{
    enum { BAD = -12902 /* kVTParameterErr */ };
    nver_encoder *s = gEQ.storage(o);
    nver_control *c = &s->c;
    const double n = nver_number(value);
    if (CFEqual(key, CFSTR("DataRateLimits"))) {                            // [bytes, seconds, bytes, seconds, ...]
        nver_control made = { 0 };
        if (value && CFGetTypeID(value) != CFArrayGetTypeID()) return BAD;
        const CFIndex count = value ? CFArrayGetCount(value) : 0;
        if (count % 2 || count / 2 > NVER_LIMITS) return BAD;
        for (CFIndex i = 0; i < count / 2; i++) {
            const double bytes = nver_number(CFArrayGetValueAtIndex(value, 2 * i)), seconds = nver_number(CFArrayGetValueAtIndex(value, 2 * i + 1));
            if (!(bytes > 0 && seconds > 0)) return BAD;
            made.limit[i].bits = bytes * 8; made.limit[i].seconds = seconds;
        }
        memcpy(c->limit, made.limit, sizeof c->limit);
        return noErr;
    }
    if (CFEqual(key, CFSTR("ConstantBitRate")) || CFEqual(key, CFSTR("VariableBitRate"))) {
        if (value && !(n >= 0)) return BAD;
        if (CFEqual(key, CFSTR("ConstantBitRate")) && !nver_can_fill()) return -12900 /* kVTPropertyNotSupportedErr */;
        nver_set_rate(s, CFEqual(key, CFSTR("ConstantBitRate")) ? NVER_CONSTANT : NVER_VARIABLE, n);
        return noErr;
    }
    if (CFEqual(key, CFSTR("VBVMaxBitRate")) || CFEqual(key, CFSTR("VBVBufferDuration"))) {
        if (value && !(n > 0)) return BAD;
        *(CFEqual(key, CFSTR("VBVMaxBitRate")) ? &c->peak : &c->buffer) = fmax(n, 0);
        return noErr;
    }
    if (CFEqual(key, CFSTR("MinAllowedFrameQP")) || CFEqual(key, CFSTR("MaxAllowedFrameQP"))) {
        if (value && !(n >= 0 && n <= NVER_QP_MAX)) return BAD;
        *(CFEqual(key, CFSTR("MinAllowedFrameQP")) ? &c->qp_low : &c->qp_high) = value ? (int)fmax(n, 1) : 0;
        if (!(c->rate > 0)) nver_steady_quality(s);
        return noErr;
    }
    const OSStatus st = gEQ.vtable(s->library)->base->set_property(s->library, key, value);
    if (st) return st;
    if (CFEqual(key, CFSTR("AverageBitRate"))) nver_set_rate(s, NVER_AVERAGE, n);
    else if (CFEqual(key, CFSTR("Quality")) && n >= 0) { s->quality = n; if (!(c->rate > 0)) nver_steady_quality(s); }
    else if (CFEqual(key, CFSTR("MaxKeyFrameInterval"))) c->interval = n > 0 && n < 1e6 ? (int)n : 0;
    else if (CFEqual(key, CFSTR("ExpectedFrameRate"))) c->fps = n > 0 ? n : 0;
    return noErr;
}
static OSStatus nver_copy_property(nveq_object o, CFStringRef key, CFAllocatorRef a, void *out)
{
    nver_encoder *s = gEQ.storage(o);
    const nver_control *c = &s->c;
    if (!out) return gEQ.vtable(s->library)->base->copy_property(s->library, key, a, out);
    const struct { CFStringRef key; bool set; double value; } numbers[] = {
        { CFSTR("ConstantBitRate"), c->rate > 0 && c->mode == NVER_CONSTANT, c->rate }, { CFSTR("VariableBitRate"), c->rate > 0 && c->mode == NVER_VARIABLE, c->rate },
        { CFSTR("VBVMaxBitRate"), c->peak > 0, c->peak }, { CFSTR("VBVBufferDuration"), c->buffer > 0, c->buffer },
        { CFSTR("MinAllowedFrameQP"), c->qp_low > 0, c->qp_low }, { CFSTR("MaxAllowedFrameQP"), c->qp_high > 0, c->qp_high } };
    for (size_t i = 0; i < sizeof numbers / sizeof *numbers; i++) if (CFEqual(key, numbers[i].key)) {
        const int64_t whole = (int64_t)numbers[i].value;
        *(CFTypeRef *)out = !numbers[i].set ? NULL : whole == numbers[i].value ? CFNumberCreate(a, kCFNumberSInt64Type, &whole) : CFNumberCreate(a, kCFNumberDoubleType, &numbers[i].value);
        return noErr;
    }
    if (CFEqual(key, CFSTR("AverageBitRate")) && c->rate > 0 && c->mode == NVER_AVERAGE) {
        const int64_t r = (int64_t)c->rate;
        *(CFTypeRef *)out = CFNumberCreate(a, kCFNumberSInt64Type, &r);
        return noErr;
    }
    if (CFEqual(key, CFSTR("DataRateLimits")) && c->limit[0].bits > 0) {
        NSMutableArray *pairs = [NSMutableArray array];
        for (int l = 0; l < NVER_LIMITS && c->limit[l].bits > 0; l++) { [pairs addObject:@((int64_t)(c->limit[l].bits / 8))]; [pairs addObject:@(c->limit[l].seconds)]; }
        *(CFTypeRef *)out = CFBridgingRetain(pairs);
        return noErr;
    }
    if (CFEqual(key, CFSTR("Quality")) && (c->rate > 0 || c->qp_low || c->qp_high)) {                                   // not the value of the last picture
        *(CFTypeRef *)out = CFNumberCreate(a, kCFNumberDoubleType, &s->quality);
        return noErr;
    }
    if (CFEqual(key, CFSTR("AllowFrameReordering"))) {                      // the libraries code no B pictures, whatever was allowed: FFmpeg
        *(CFTypeRef *)out = CFRetain(kCFBooleanFalse);                      // asks, and otherwise wants a decode time on every picture
        return noErr;
    }
    return gEQ.vtable(s->library)->base->copy_property(s->library, key, a, out);
}
static OSStatus nver_copy_supported(nveq_object o, CFDictionaryRef *out)
{
    nveq_object e = nveq_library_encoder(o);
    const OSStatus st = gEQ.vtable(e)->encoder->copy_supported(e, out);
    if (st || !out || !*out) return st;
    NSMutableDictionary *d = [(__bridge NSDictionary *)*out mutableCopy];
    for (NSString *key in @[ @"DataRateLimits", @"ConstantBitRate", @"VariableBitRate", @"VBVMaxBitRate", @"VBVBufferDuration", @"MinAllowedFrameQP", @"MaxAllowedFrameQP" ])
        if (!d[key] && (nver_can_fill() || ![key isEqual:@"ConstantBitRate"])) d[key] = @{ @"PropertyReadWriteStatus": @"ReadWrite", @"ShouldBeSerialized": @YES };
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
    NSDictionary *again = nil;                                              // the options to code it again with
    nver_control *c = &s->c;
    int qp = nver_next_qp(c, nver_seconds(pts, NAN), nver_seconds(duration, 0));
    nver_picture kept = { 0 }, *before = nver_out;
    OSStatus st = noErr;
    for (int i = 0; i < NVER_TRIES; i++) {
        nver_picture p = { .second = kept.sample != NULL };
        nver_library_quality(s, nver_quality_for_qp(qp));
        nver_out = &p;
        st = lib->encode(s->library, frame, image, pts, duration, options, info);
        nver_out = before;
        if (!p.sample) break;                                               // an error, or no picture: what is kept goes out
        if (kept.sample) CFRelease(kept.sample);
        kept = p;
        kept.qp = qp;
        const int higher = nver_again_qp(c, qp, p.bits, p.key);
        if (higher <= qp || i + 1 == NVER_TRIES || !nver_force_key) break;
        qp = higher;
        if (!i) {
            NSMutableDictionary *key = options ? [(__bridge NSDictionary *)options mutableCopy] : [NSMutableDictionary dictionary];
            key[(__bridge NSString *)*nver_force_key] = @YES;
            options = (__bridge CFDictionaryRef)(again = key);
        }
    }
    if (!kept.sample) return st;
    qp = kept.qp;
    const double fill = floor(nver_fill(c, kept.bits) / 8);
    CMSampleBufferRef longer = fill >= 16 ? nver_filled(kept.sample, s->codec, (size_t)fill) : NULL;
    nver_coded(c, qp, kept.bits, longer ? fill * 8 : 0, kept.key, again != nil);
    st = nver_emit(kept.session, kept.frame, noErr, kept.flags, longer ? longer : kept.sample);
    if (longer) CFRelease(longer);
    CFRelease(kept.sample);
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
