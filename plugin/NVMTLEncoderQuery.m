// VTCopySupportedPropertyDictionaryForEncoder answers while this process has an encode session open.
//
// VideoToolbox has no lighter way to ask an encoder for its properties: the call makes a whole second encoder, starts a
// session on it, copies the dictionary and throws both away. The NVENC libraries hold one engine per process and refuse
// that second StartSession, so the call failed with -12908 exactly when a client asks after creating its session, as
// FFmpeg does ("Error retrieving the supported property dictionary").
//
// The encoder made for that call never encodes, so it gets no engine: it hands the property calls to an encoder of the
// library that is never started. Every other encoder is the library's own, with its rate steered (NVMTLEncoderRate.m): one
// engine per process, and a real second session is refused as before, which is what lets a client fall back to another encoder.
//
// The call is told from a session by its two return addresses: the factory runs below VTCompressionSessionCreate, and
// that is called from VTCopySupportedPropertyDictionaryForEncoder itself. If a macOS release calls it in another way, the
// library's encoder is used and the call fails as it did. NVMTL_NO_ENCODER_QUERY_FIX turns this off.
#include <execinfo.h>
#include <CoreMedia/CoreMedia.h>

typedef struct OpaqueCMBaseObject *nveq_object;
typedef OSStatus (*nveq_factory)(uint32_t, CFAllocatorRef, nveq_object *);

// CoreMedia's class tables (WebKit's CMBaseObjectSPI.h): packed to 4 bytes
#pragma pack(push, 4)
typedef struct {
    uint32_t version;
    size_t storage;
    Boolean (*equal)(nveq_object, nveq_object);
    OSStatus (*invalidate)(nveq_object);
    void (*finalize)(nveq_object);
    CFStringRef (*describe)(nveq_object);
    OSStatus (*copy_property)(nveq_object, CFStringRef, CFAllocatorRef, void *);
    OSStatus (*set_property)(nveq_object, CFStringRef, CFTypeRef);
    void *more[2];
} nveq_base_class;
typedef struct {
    uint32_t version;
    OSStatus (*start)(nveq_object, void *session, CMVideoDimensions);
    OSStatus (*encode)(nveq_object, void *frame, CVImageBufferRef, CMTime, CMTime, CFDictionaryRef, uint32_t *);
    OSStatus (*complete)(nveq_object, CMTime);
    OSStatus (*copy_supported)(nveq_object, CFDictionaryRef *);
    void *more[8];
} nveq_encoder_class;
#pragma pack(pop)
typedef struct { const void *reserved; const nveq_base_class *base; const nveq_encoder_class *encoder; } nveq_vtable;

enum { NVEQ_H264, NVEQ_HEVC, NVEQ_CODECS, NVEQ_NO_SESSION = -12903 /* kVTInvalidSessionErr */ };
static struct {
    nveq_factory library[NVEQ_CODECS];
    const void *session_create, *query;      // VideoToolbox's two functions
    OSStatus (*derive)(CFAllocatorRef, const nveq_vtable *, const void *class_id, nveq_object *);
    void *(*storage)(nveq_object);
    const nveq_vtable *(*vtable)(nveq_object);
    const void *(*class_id)(void);
} gEQ;

static nveq_object nveq_library_encoder(nveq_object o) { return *(nveq_object *)gEQ.storage(o); }
static OSStatus nveq_start(nveq_object o, void *session, CMVideoDimensions size) { (void)o; (void)session; (void)size; return noErr; }
static OSStatus nveq_encode(nveq_object o, void *frame, CVImageBufferRef image, CMTime pts, CMTime duration, CFDictionaryRef options, uint32_t *info)
{
    (void)o; (void)frame; (void)image; (void)pts; (void)duration; (void)options; (void)info;
    return NVEQ_NO_SESSION;
}
static OSStatus nveq_complete(nveq_object o, CMTime until) { (void)o; (void)until; return noErr; }
static OSStatus nver_copy_supported(nveq_object o, CFDictionaryRef *out);
static OSStatus nveq_copy_property(nveq_object o, CFStringRef key, CFAllocatorRef a, void *out)
{
    nveq_object e = nveq_library_encoder(o);
    return gEQ.vtable(e)->base->copy_property(e, key, a, out);
}
static OSStatus nveq_set_property(nveq_object o, CFStringRef key, CFTypeRef value)
{
    nveq_object e = nveq_library_encoder(o);
    return gEQ.vtable(e)->base->set_property(e, key, value);
}
static OSStatus nveq_invalidate(nveq_object o) { (void)o; return noErr; }
static void nveq_finalize(nveq_object o)
{
    nveq_object e = nveq_library_encoder(o);
    if (e) CFRelease((CFTypeRef)e);
}
static CFStringRef nveq_describe(nveq_object o) { (void)o; return CFSTR("NVENC encoder for a property query"); }

// the tables' function pointers lie at 4 + 8n; held 4 bytes into an 8-byte aligned wrapper they can take chained fixups
static const struct { uint32_t pad; nveq_base_class c; } __attribute__((aligned(8))) nveq_base = { 0, {
    .version = 1, .storage = sizeof(nveq_object), .invalidate = nveq_invalidate, .finalize = nveq_finalize,
    .describe = nveq_describe, .copy_property = nveq_copy_property, .set_property = nveq_set_property } };
static const struct { uint32_t pad; nveq_encoder_class c; } __attribute__((aligned(8))) nveq_encoder = { 0, {
    .version = 1, .start = nveq_start, .encode = nveq_encode, .complete = nveq_complete, .copy_supported = nver_copy_supported } };
static const nveq_vtable nveq_table = { NULL, &nveq_base.c, &nveq_encoder.c };

#include "NVMTLEncoderRate.m"

static bool nveq_called_by(const void *address, const void *function)
{
    Dl_info d;
    return dladdr(address, &d) && d.dli_saddr == function && (const char *)address - (const char *)function < 256;
}
static __attribute__((noinline)) bool nveq_is_property_query(void)
{
    void *pc[24];
    const int n = backtrace(pc, 24);
    for (int i = 1; i + 1 < n; i++)
        if (nveq_called_by(pc[i], gEQ.session_create)) return nveq_called_by(pc[i + 1], gEQ.query);
    return false;
}
static OSStatus nveq_create(int codec, uint32_t type, CFAllocatorRef a, nveq_object *out)
{
    if (!nveq_is_property_query()) {
        const OSStatus made = gEQ.library[codec](type, a, out);
        if (!made && *out) nver_wrap(codec, a, out);
        return made;
    }
    nveq_object e = NULL, o = NULL;
    OSStatus st = gEQ.library[codec](type, a, &e);
    if (st || !e) return st ? st : NVEQ_NO_SESSION;
    st = gEQ.derive(a, &nveq_table, gEQ.class_id(), &o);
    if (st || !o) { CFRelease((CFTypeRef)e); return st ? st : NVEQ_NO_SESSION; }
    *(nveq_object *)gEQ.storage(o) = e;
    *out = o;
    return noErr;
}
static OSStatus nveq_create_h264(uint32_t type, CFAllocatorRef a, nveq_object *out) { return nveq_create(NVEQ_H264, type, a, out); }
static OSStatus nveq_create_hevc(uint32_t type, CFAllocatorRef a, nveq_object *out) { return nveq_create(NVEQ_HEVC, type, a, out); }

// The factory to register for a library's own: the same one where anything needed here is missing.
static void *nvmtl_encoder_query_factory(void *library, bool hevc)
{
    if (!library || getenv("NVMTL_NO_ENCODER_QUERY_FIX")) return library;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        gEQ.session_create = dlsym(RTLD_DEFAULT, "VTCompressionSessionCreate");
        gEQ.query = dlsym(RTLD_DEFAULT, "VTCopySupportedPropertyDictionaryForEncoder");
        gEQ.derive = dlsym(RTLD_DEFAULT, "CMDerivedObjectCreate");
        gEQ.storage = dlsym(RTLD_DEFAULT, "CMBaseObjectGetDerivedStorage");
        gEQ.vtable = dlsym(RTLD_DEFAULT, "CMBaseObjectGetVTable");
        gEQ.class_id = dlsym(RTLD_DEFAULT, "VTVideoEncoderGetClassID");
    });
    if (!gEQ.session_create || !gEQ.query || !gEQ.derive || !gEQ.storage || !gEQ.vtable || !gEQ.class_id) return library;
    gEQ.library[hevc ? NVEQ_HEVC : NVEQ_H264] = (nveq_factory)library;
    return hevc ? (void *)nveq_create_hevc : (void *)nveq_create_h264;
}
