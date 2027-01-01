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
// VP9, 10 bits: the same, once the picture setup names the depth of the references (NVDEC_BLACKWELL_VP9_REF_DEPTH below).
// VP9, 12 bits: not measured (VideoToolbox's clients here cannot ask for it), refused.
// AV1, 8 and 10 bits: 352x288 to 2160p, tiles, hidden frames, film grain: every picture as dav1d's, once the picture setup names
// the depth of the references and the second area of the line buffer (NVDEC_BLACKWELL_AV1_* below). Without the second, pictures
// with references wider than about 352 ended in error status 5 or 0xd, not always the same ones.
// HEVC, 4:2:2 and 4:4:4, 8 and 10 bits (4:2:0 as well, but the regular decoder has that): 640x360 to 8192 wide, every picture as
// ffmpeg's, with the same buffer, the same second area and the depth of the references in the setup (NVDEC_BLACKWELL_HEVC_*).
// VP9 and AV1: pictures whose references have another size (a resolution change without a key frame) are refused.
#pragma once
// Blackwell only, in no public header (clc9b0.h ends at 0x4d8). The engine wrote 8 bytes per pixel of picture width into it.
#define NVDEC_BLACKWELL_SET_LINE_BUF_OFFSET 0x000004dcu
#define NVDEC_BLACKWELL_LINE_BUF_SIZE(w) ((size_t)(w) * 16)
// Blackwell only: nvdec_vp9_pic_s byte 67 (reserved1[2]), bits 2 to 5, is the bit depth of the references minus 8. With 0 the engine
// writes 10-bit pictures but reads the references as 8-bit ones, byte for byte. Found by trying the reserved bits: of bits 24 to 31
// of the word at 64, 2 and 3 (values 1 and 2) make a 10-bit copy of a picture exact, 4 and 5 (4 and 8) end in status 0x10, the
// others change nothing.
#define NVDEC_BLACKWELL_VP9_REF_DEPTH_BYTE 2
#define NVDEC_BLACKWELL_VP9_REF_DEPTH(depth) ((unsigned char)(((depth) - 8) << 2))
// The same field in nvdec_av1_pic_s: bits 21 to 24 of its last word, in reserved_stat (bits 15 to 31). And the setup is longer than
// the public structure: the third word after it is where, in the line buffer and in units of 256 bytes, the engine keeps 8 bytes
// per pixel of picture width while it decodes pictures with references. At 0 that is on top of the area every picture uses (2 bytes
// per pixel). Found by pointing the words there at free memory.
#define NVDEC_BLACKWELL_AV1_REF_DEPTH(depth) ((unsigned)((depth) - 8) << 6)
#define NVDEC_BLACKWELL_AV1_INTER_LINES_WORD 2
#define NVDEC_BLACKWELL_AV1_INTER_LINES(w) NVDEC_BLACKWELL_LINE_BUF_SIZE(w)
#define NVDEC_BLACKWELL_AV1_LINE_BUF_SIZE(w) (2 * NVDEC_BLACKWELL_LINE_BUF_SIZE(w))
// nvdec_hevc_pic_s has both: the depth in bits 2 to 5 of reserved7, as VP9's (values 1 and 2 make a 10-bit copy exact, 4 and 8 do
// not), and the second area in the third word after the structure, as AV1's; without it pictures with references are wrong, without
// an error. Written at 8192 pixels of 4:4:4, 10 bits: 0.6 bytes per pixel in the first area, 4 in the second.
#define NVDEC_BLACKWELL_HEVC_REF_DEPTH(depth) ((unsigned short)(((depth) - 8) << 2))
#define NVDEC_BLACKWELL_HEVC_INTER_LINES_WORD 2
#define NVDEC_CLASS_GA10X 0xc7b0u
#define NVDEC_CLASS_ADA 0xc9b0u
#define NVDEC_CLASS_BLACKWELL 0xcfb0u
static inline int nvdec_class_blackwell(unsigned cls) { return cls == NVDEC_CLASS_BLACKWELL; }
// NVENCVT_BLACKWELL_AV1DEC: on for any value except unset, empty and "0" (it was on for "0" too, so =0 could not turn it off)
static inline int nvdec_blackwell_optin(const char *v) { return v && v[0] && !(v[0] == '0' && !v[1]); }
// NVENCVT_BLACKWELL_HEVCDEC: the other way round, on unless it is "0"
static inline int nvdec_blackwell_unless_off(const char *v) { return !(v && v[0] == '0' && !v[1]); }
// does this NVDEC class decode AV1 (and, with it, run the VP9 setup this library has)
static inline int nvdec_class_av1(unsigned cls, int blackwellOptIn)
{
    return cls == NVDEC_CLASS_GA10X || cls == NVDEC_CLASS_ADA || (blackwellOptIn && cls == NVDEC_CLASS_BLACKWELL);
}
