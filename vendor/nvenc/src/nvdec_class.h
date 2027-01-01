// nvdec_class.h: which NVDEC classes the AV1 and VP9 decoders accept. Pure functions (tools/test_nvdec_class.py builds them
// on a host).
//
// GA10x (0xc7b0) and Ada (0xc9b0) have AV1 and are measured. Blackwell's class 0xcfb0 is public only as a number: its methods
// are in no public header, and the AV1 and VP9 picture setups here are written for the older classes. So Blackwell is
// accepted only when the user opts in (NVENCVT_BLACKWELL_VP9DEC=1 or NVENCVT_BLACKWELL_AV1DEC=1).
// Measured on an RTX 5080 (GB203): class 0xcfb0 takes the c9b0 methods and picture setups of both codecs, writes the
// planes in Turing's layout (its H.264 pictures are in Blackwell's), and needs one buffer the headers do not know: without
// it the first picture with references is a fault at address 0 (NVDEC_BLACKWELL_SET_LINE_BUF_OFFSET below).
// VP9, 8 bits: 720p to 2160p, tiles, hidden frames, error resilient: every picture as libvpx's.
// VP9, 10 bits: pictures with references come out wrong without an error, so it is refused.
// AV1: key frames are right and so are pictures up to about three 128x128 superblocks wide; wider ones with references mostly
// end in error status 5 (not always the same ones), cause unknown. Not for use.
#pragma once
// Blackwell only, in no public header (clc9b0.h ends at 0x4d8). The engine wrote 8 bytes per pixel of picture width into it.
#define NVDEC_BLACKWELL_SET_LINE_BUF_OFFSET 0x000004dcu
#define NVDEC_BLACKWELL_LINE_BUF_SIZE(w) ((size_t)(w) * 16)
#define NVDEC_CLASS_GA10X 0xc7b0u
#define NVDEC_CLASS_ADA 0xc9b0u
#define NVDEC_CLASS_BLACKWELL 0xcfb0u
static inline int nvdec_class_blackwell(unsigned cls) { return cls == NVDEC_CLASS_BLACKWELL; }
// NVENCVT_BLACKWELL_AV1DEC: on for any value except unset, empty and "0" (it was on for "0" too, so =0 could not turn it off)
static inline int nvdec_blackwell_optin(const char *v) { return v && v[0] && !(v[0] == '0' && !v[1]); }
// does this NVDEC class decode AV1 (and, with it, run the VP9 setup this library has)
static inline int nvdec_class_av1(unsigned cls, int blackwellOptIn)
{
    return cls == NVDEC_CLASS_GA10X || cls == NVDEC_CLASS_ADA || (blackwellOptIn && cls == NVDEC_CLASS_BLACKWELL);
}
