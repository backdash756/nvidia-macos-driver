// nvencvt_choice.h (part of nvencvt_dec.c): the H.264 decoder an app gets on GB203 when it asks for none in particular.
//
// Two decoders can serve it: NullMoth's own (libnvdec_h264.dylib, "the regular one") and this library's ("ours"). The regular
// one is preferred where it is known to be right. Measured against a software decoder, it refuses interlaced streams, scaling
// matrices and everything but 8-bit 4:2:0, and gets three things wrong that it does not refuse: full-range video, a start at a
// picture that is no IDR (seeking in an open-GOP film), and every picture after a gap in frame_num.
//
// What the parameter sets tell is settled in startSession: an error there makes VideoToolbox take the next decoder, which is
// ours (measured). What only the pictures tell is looked up in each access unit before the regular decoder sees it. Then ours
// takes over in the same session: it decodes the references since the last IDR again, without output, and goes on with the
// picture at hand. The client sees neither an error nor a missing picture.
//
// NVENCVT_NO_H264_CHOICE=1 leaves it out: then ours decodes everything, as before.
#pragma once

#define DECODER_ID_CHOICE "org.nvenc.videodecoder.avc.choice"
enum { CHOICE_MAX_REFS = 1024, CHOICE_MAX_SLICES = 40 };
static const size_t CHOICE_MAX_BYTES = 96u << 20;

typedef OSStatus (*DecoderFactory)(FourCharCode, CFAllocatorRef, VTVideoDecoderRef *);
static DecoderFactory gRegularFactory;

typedef struct {
    pthread_mutex_t lock;
    VTVideoDecoderSession session;
    CMVideoFormatDescriptionRef fmt;
    VTVideoDecoderRef regular, ours;        // the one in use; ours from the switch on
    H264Params *pp; int nalLen;
    int prevRef;                            // PrevRefFrameNum (7.4.3), -1 before the first IDR
    struct ChoiceRef { uint8_t *p; size_t n; } *ref; int nref; size_t bytes;   // reference pictures since the last IDR, as coded
    bool tooLong;                           // ... were too many to keep: change over at the next IDR, where nothing is needed
    unsigned frames;
    uint8_t *tmp; size_t tmpCap;
} Choice;
static Choice *choice(CMBaseObjectRef o) { return *(Choice **)CMBaseObjectGetDerivedStorage(o); }
static const DecoderClass *choice_class(VTVideoDecoderRef d) { return ((const DecoderVTable *)CMBaseObjectGetVTable(d))->decoderClass; }
static void choice_forget(Choice *c) { for (int i = 0; i < c->nref; i++) free(c->ref[i].p); c->nref = 0; c->bytes = 0; }
static void choice_drop(VTVideoDecoderRef *d)
{
    if (!*d) return;
    const CMBaseClass *b = CMBaseObjectGetVTable(*d)->baseClass;
    if (b->invalidate) b->invalidate(*d);
    CFRelease(*d); *d = NULL;
}

// What the parameter sets say: NULL when the regular decoder is right for such a stream, else why not.
static const char *choice_sps(const H264Sps *s)
{
    const unsigned W = (unsigned)(s->pic_width_in_mbs_minus1 + 1) * 16, H = (unsigned)(s->pic_height_in_map_units_minus1 + 1) * 16;
    const bool constrained = s->constraint_flags & 0x40;      // constraint_set1: no slice groups, arbitrary order or redundant slices
    if (!(s->profile_idc == 100 || s->profile_idc == 77 || (s->profile_idc == 66 && constrained))) return "profile";
    if (s->chroma_format_idc != 1 || s->bit_depth_luma_minus8 || s->bit_depth_chroma_minus8 || s->qpprime_y_zero_transform_bypass_flag) return "not 8-bit 4:2:0";
    if (!s->frame_mbs_only_flag) return "interlaced";
    if (s->seq_scaling_matrix_present_flag) return "scaling matrices";
    if (s->video_full_range_flag) return "full range";
    if (s->gaps_in_frame_num_value_allowed_flag) return "frame_num gaps";
    if (s->crop_x0 || s->crop_y0) return "cropped left or top";
    if (W < 48 || H < 48 || W > 4096 || H > 4096) return "size";
    return NULL;
}
static const char *choice_sets(Choice *c, CMVideoFormatDescriptionRef fmt)
{
    size_t count = 0; int nsps = 0, npps = 0;
    if (CMVideoFormatDescriptionGetH264ParameterSetAtIndex(fmt, 0, NULL, NULL, &count, &c->nalLen) || !count) return "no parameter sets";
    for (size_t i = 0; i < count; i++) {
        const uint8_t *p; size_t n;
        if (CMVideoFormatDescriptionGetH264ParameterSetAtIndex(fmt, i, &p, &n, NULL, NULL) || !n) return "parameter set missing";
        const int t = p[0] & 31;
        if (t == H264_NAL_SPS) { if (++nsps > 1 || h264_parse_sps(c->pp, p, n)) return "sequence parameter sets"; }
        else if (t == H264_NAL_PPS) { npps++; if (h264_parse_pps(c->pp, p, n)) return "picture parameter set"; }
        else return "parameter set of another kind";
    }
    if (!nsps || !npps) return "parameter set missing";
    for (int i = 0; i < 32; i++) if (c->pp->sps[i].valid) { const char *why = choice_sps(&c->pp->sps[i]); if (why) return why; }
    for (int i = 0; i < 256; i++) if (c->pp->pps[i].valid && (c->pp->pps[i].pic_scaling_matrix_present_flag || c->pp->pps[i].num_slice_groups_minus1)) return "scaling matrices or slice groups";
    return NULL;
}
static bool choice_known_set(Choice *c, const uint8_t *nal, size_t len)
{
    size_t count = 0; const uint8_t *p; size_t n;
    CMVideoFormatDescriptionGetH264ParameterSetAtIndex(c->fmt, 0, NULL, NULL, &count, NULL);
    for (size_t i = 0; i < count; i++)
        if (!CMVideoFormatDescriptionGetH264ParameterSetAtIndex(c->fmt, i, &p, &n, NULL, NULL) && n == len && !memcmp(p, nal, n)) return true;
    return false;
}

// One access unit, before the regular decoder gets it: NULL when it is right for it, else why not. *first: its first slice
// (nal_unit_type 0: no picture in it).
static const char *choice_picture(Choice *c, const uint8_t *p, size_t len, H264Slice *first)
{
    size_t pos = 0, n; const uint8_t *nal; int slices = 0; H264Slice s, last;
    memset(first, 0, sizeof *first);
    while (h264_next_lenpfx(p, len, c->nalLen, &pos, &nal, &n)) {
        if (!n) continue;
        const int t = nal[0] & 31;
        if (t == H264_NAL_SPS || t == H264_NAL_PPS) { if (!choice_known_set(c, nal, n)) return "new parameter sets in a picture"; continue; }
        if (t == H264_NAL_SEI || (t >= H264_NAL_AUD && t <= 12)) continue;
        if (t != H264_NAL_SLICE && t != H264_NAL_IDR) return "NAL unit type";
        if (h264_parse_slice_header(c->pp, nal, n, &s)) return "slice header";
        if (s.slice_type == H264_SLICE_SP || s.slice_type == H264_SLICE_SI || s.redundant_pic_cnt || s.field_pic_flag) return "slice type";
        if (++slices > CHOICE_MAX_SLICES) return "slices";
        if (slices == 1) { if (s.first_mb_in_slice) return "slice order"; *first = s; }
        else if (h264_new_picture(c->pp, &last, &s)) return "two pictures in a sample";
        else if (s.first_mb_in_slice <= last.first_mb_in_slice) return "slice order";
        last = s;
    }
    if (!slices) return NULL;
    const H264Sps *sps = &c->pp->sps[c->pp->pps[first->pps_id].sps_id];
    if (first->idr) return first->long_term_reference_flag ? "long-term reference" : c->tooLong ? "long GOP" : NULL;
    if (c->prevRef < 0) return "start without an IDR picture";
    if (first->frame_num != c->prevRef && first->frame_num != (c->prevRef + 1) % (1 << (sps->log2_max_frame_num_minus4 + 4))) return "frame_num gap";
    for (int i = 0; i < first->n_mmco; i++) if (first->mmco[i].op != 1) return "long-term reference";
    return NULL;
}

// Ours from here on: the regular decoder gives its pictures out and goes, ours decodes the references it needs.
static OSStatus choice_switch(Choice *c, const char *why)
{
    const DecoderClass *k = choice_class(c->regular);
    if (k->finishDelayedFrames) k->finishDelayedFrames(c->regular);
    VTVideoDecoderRef d = NULL;
    OSStatus st = NVDecVT_CreateInstance(kCMVideoCodecType_H264, NULL, &d);
    if (!st) st = d_startSession(d, c->session, c->fmt);
    if (st) { DLOG("choice: %s, but our decoder did not start (%d)", why, (int)st); if (d) choice_drop(&d); return st; }
    const double t0 = nowms(); const int refs = c->nref;
    DState *s = dstate(d);
    pthread_mutex_lock(&s->lock);
    for (int i = 0; i < c->nref; i++) { h264_sample(s, c->ref[i].p, c->ref[i].n); while (h264dec_pop(&s->dec)) h264dec_release(&s->dec, s->dec.cur_surf); }
    pthread_mutex_unlock(&s->lock);
    choice_forget(c); choice_drop(&c->regular);
    c->ours = d;
    DLOG("choice: our decoder from picture %u on (%s), %d references decoded again in %.1f ms", c->frames, why, refs, nowms() - t0);
    return noErr;
}
static void choice_keep(Choice *c, const uint8_t *p, size_t len)
{
    if (c->tooLong) return;
    uint8_t *q = c->nref < CHOICE_MAX_REFS && c->bytes + len <= CHOICE_MAX_BYTES ? malloc(len) : NULL;
    if (!q) { c->tooLong = true; choice_forget(c); return; }
    memcpy(q, p, len); c->ref[c->nref++] = (struct ChoiceRef){ q, len }; c->bytes += len;
}

static OSStatus choice_start(VTVideoDecoderRef o, VTVideoDecoderSession session, CMVideoFormatDescriptionRef fmt)
{
    Choice *c = choice(o);
    const char *why = c->pp && c->ref ? choice_sets(c, fmt) : "memory";
    if (why) { DLOG("choice: left to our decoder (%s)", why); return kVTVideoDecoderUnsupportedDataFormatErr; }
    OSStatus st = gRegularFactory(kCMVideoCodecType_H264, NULL, &c->regular);
    if (!st) st = choice_class(c->regular)->startSession(c->regular, session, fmt);
    if (st) { DLOG("choice: the regular decoder refused (%d)", (int)st); choice_drop(&c->regular); return st; }
    c->session = session; c->fmt = (CMVideoFormatDescriptionRef)CFRetain(fmt);
    DLOG("choice: regular decoder");
    return noErr;
}
static OSStatus choice_decode(VTVideoDecoderRef o, VTVideoDecoderFrame frame, CMSampleBufferRef sb, VTDecodeFrameFlags flags, VTDecodeInfoFlags *info)
{
    Choice *c = choice(o);
    pthread_mutex_lock(&c->lock);
    OSStatus st = noErr;
    if (c->regular) {
        CMBlockBufferRef bb = CMSampleBufferGetDataBuffer(sb);
        size_t len = bb ? CMBlockBufferGetDataLength(bb) : 0, avail = 0; char *p = NULL; H264Slice first = { 0 };
        if (len && (CMBlockBufferGetDataPointer(bb, 0, &avail, NULL, &p) || avail < len)) {
            if (c->tmpCap < len) { free(c->tmp); c->tmp = malloc(len); c->tmpCap = c->tmp ? len : 0; }
            p = c->tmp && !CMBlockBufferCopyDataBytes(bb, 0, len, c->tmp) ? (char *)c->tmp : NULL;
        }
        const char *why = p ? choice_picture(c, (const uint8_t *)p, len, &first) : "unreadable sample";
        if (first.idr) choice_forget(c);
        if (why) st = choice_switch(c, why);
        else {
            if (first.nal_ref_idc) { if (first.idr) c->tooLong = false; c->prevRef = first.frame_num; choice_keep(c, (const uint8_t *)p, len); }
            c->frames++;
            st = choice_class(c->regular)->decodeFrame(c->regular, frame, sb, flags, info);
            // not foreseen: this picture is lost, the ones after it are not
            if (st) { DLOG("choice: the regular decoder failed (%d)", (int)st); choice_switch(c, "the regular decoder failed"); }
            pthread_mutex_unlock(&c->lock);
            return st;
        }
    }
    VTVideoDecoderRef ours = c->ours;
    c->frames++;
    pthread_mutex_unlock(&c->lock);
    return st ? st : ours ? d_decodeFrame(ours, frame, sb, flags, info) : kVTVideoDecoderMalfunctionErr;
}
static OSStatus choice_finish(VTVideoDecoderRef o)
{
    Choice *c = choice(o);
    if (c->ours) return d_finishDelayed(c->ours);
    return c->regular && choice_class(c->regular)->finishDelayedFrames ? choice_class(c->regular)->finishDelayedFrames(c->regular) : noErr;
}
static OSStatus choice_invalidate(CMBaseObjectRef o)
{
    Choice *c = choice(o); if (!c) return noErr;
    pthread_mutex_lock(&c->lock);
    choice_drop(&c->regular); choice_drop(&c->ours); choice_forget(c);
    if (c->fmt) { CFRelease(c->fmt); c->fmt = NULL; }
    pthread_mutex_unlock(&c->lock);
    return noErr;
}
static void choice_finalize(CMBaseObjectRef o)
{
    Choice *c = choice(o); if (!c) return;
    choice_invalidate(o); pthread_mutex_destroy(&c->lock); free(c->pp); free(c->ref); free(c->tmp); free(c);
    *(Choice **)CMBaseObjectGetDerivedStorage(o) = NULL;
}
static CFStringRef choice_desc(CMBaseObjectRef o) { return choice(o)->ours ? CFSTR("H.264 decoder (NVDEC): nvenc, after a switch") : CFSTR("H.264 decoder (NVDEC): regular"); }

static struct { uint32_t pad; CMBaseClass c; } __attribute__((aligned(8))) gChoiceBase = { 0, { .version = 1, .derivedStorageSize = sizeof(void *),
    .invalidate = choice_invalidate, .finalize = choice_finalize, .copyDebugDescription = choice_desc, .copyProperty = b_copyProperty, .setProperty = b_setProperty } };
static const struct { uint32_t pad; DecoderClass c; } __attribute__((aligned(8))) gChoiceDec = { 0, { .version = 1, .startSession = choice_start,
    .decodeFrame = choice_decode, .copySupportedPropertyDictionary = d_copySupported, .setProperties = d_setProperties,
    .copySerializableProperties = d_copySerializable, .canAcceptFormatDescription = d_canAccept, .finishDelayedFrames = choice_finish } };
static const DecoderVTable gChoiceVT = { .base = { NULL, &gChoiceBase.c }, .decoderClass = &gChoiceDec.c };

static OSStatus choice_create(FourCharCode codec, CFAllocatorRef al, VTVideoDecoderRef *out)
{
    (void)codec;
    CMBaseObjectRef o = NULL;
    const OSStatus st = CMDerivedObjectCreate(al, &gChoiceVT.base, VTVideoDecoderGetClassID(), &o);
    if (st) return st;
    Choice *c = calloc(1, sizeof *c);
    if (!c) { CFRelease(o); return kVTAllocationFailedErr; }
    pthread_mutex_init(&c->lock, NULL);
    c->pp = calloc(1, sizeof *c->pp); c->ref = calloc(CHOICE_MAX_REFS, sizeof *c->ref); c->prevRef = -1;
    *(Choice **)CMBaseObjectGetDerivedStorage(o) = c;
    *out = o;
    return noErr;
}

// The regular decoder's library, if the plugin has loaded it from beside this one (NVMTL_NO_NVDEC: it has not).
static bool choice_find_regular(void)
{
    Dl_info di; char path[1200];
    if (!dladdr((const void *)choice_find_regular, &di) || !di.dli_fname) return false;
    const char *slash = strrchr(di.dli_fname, '/');
    if (!slash) return false;
    snprintf(path, sizeof path, "%.*s/libnvdec_h264.dylib", (int)(slash - di.dli_fname), di.dli_fname);
    void *h = dlopen(path, RTLD_NOW | RTLD_LOCAL | RTLD_NOLOAD);
    gRegularFactory = h ? (DecoderFactory)dlsym(h, "NVDecH264_CreateInstance") : NULL;
    return gRegularFactory != NULL;
}
// The decode service keeps ours for everything: the plugin's authors saw green pictures in its clients with the regular one.
// NVENCVT_H264_CHOICE_SERVICE=1 tries it there.
static bool choice_wanted(void)
{
    if (getenv("NVENCVT_NO_H264_CHOICE")) return false;
    return strncmp(getprogname(), "VTDecoderXPCService", 19) || getenv("NVENCVT_H264_CHOICE_SERVICE");
}
