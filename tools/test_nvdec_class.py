#!/usr/bin/env python3
"""#630: which NVDEC classes the AV1 and VP9 decoders accept (vendor/nvenc/src/nvdec_class.h, host build), and that the
Blackwell path is opt-in. What was measured on a card is listed at the end."""
import pathlib, subprocess, tempfile, sys
root = pathlib.Path(__file__).resolve().parents[1]; V = root / 'vendor/nvenc'
F = []
def arm(n, ok):
    print(("ok   " if ok else "FAIL ") + n)
    if not ok: F.append(n)
t = r'''
#include <assert.h>
#include <stdio.h>
#include "nvdec_class.h"
#include "hevcparse.h"
int main(void) {
    assert(nvdec_class_av1(0xc7b0, 0) && nvdec_class_av1(0xc9b0, 0));          // GA10x and Ada: always
    assert(!nvdec_class_av1(0xc4b0, 0) && !nvdec_class_av1(0xc4b0, 1));        // Turing: never
    assert(!nvdec_class_av1(0xc6b0, 1));                                       // GA100: never
    assert(!nvdec_class_av1(0xcfb0, 0));                                       // Blackwell: not by default
    assert(nvdec_class_av1(0xcfb0, 1));                                        // Blackwell: with the opt-in
    assert(!nvdec_class_av1(0, 1));                                            // no class (RM answered 0): none
    assert(nvdec_class_blackwell(0xcfb0) && !nvdec_class_blackwell(0xc9b0));
    assert(nvdec_blackwell_unless_off(0) && nvdec_blackwell_unless_off("") && nvdec_blackwell_unless_off("1") && !nvdec_blackwell_unless_off("0"));
    HevcSps s = { .chroma_format_idc = 2, .bit_depth_luma = 10, .bit_depth_chroma = 10, .width = 64, .height = 8192, .general_profile_idc = 4 }, q;
    assert(!hevc_blackwell_unmeasured(&s));                                    // what was measured is taken, anything else refused
#define REFUSED(f, v) (q = s, q.f = (v), hevc_blackwell_unmeasured(&q) != NULL)
    assert(REFUSED(chroma_format_idc, 0) && REFUSED(chroma_format_idc, 1) && !REFUSED(chroma_format_idc, 3) && REFUSED(separate_colour_plane_flag, 1));
    assert(REFUSED(bit_depth_luma, 12) && REFUSED(bit_depth_chroma, 8) && REFUSED(width, 56) && REFUSED(height, 8200));
    assert(REFUSED(extended_precision_processing, 1) && REFUSED(cabac_bypass_alignment_enabled, 1) && REFUSED(unread_extension, 1) && REFUSED(general_profile_idc, 9));
    puts("class gate ok"); return 0;
}'''
with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d); (d/'t.c').write_text(t)
    subprocess.run(['clang','-std=c11','-Wall','-Werror',f'-I{V}/src',str(d/'t.c'),str(V/'src/hevcparse.c'),'-o',str(d/'t')],check=True)
    o = subprocess.run([str(d/'t')],capture_output=True,text=True)
    arm("class gate: GA10x and Ada yes; Turing and GA100 never; Blackwell only with the opt-in; class 0 never", o.returncode==0 and 'class gate ok' in o.stdout)
av1=(V/'src/av1dec.c').read_text(); vp9=(V/'src/vp9dec.c').read_text(); reg=(V/'vt/nvencvt_dec.c').read_text()
arm("AV1 open uses the shared gate and the env opt-in", 'nvdec_class_av1(cls, nvdec_blackwell_optin(getenv("NVENCVT_BLACKWELL_AV1DEC")))' in av1 and 'cls != 0xc7b0 && cls != 0xc9b0' not in av1)
arm("AV1 and VP9 planes are read in Turing's layout on every class (measured on GB203), with the layout kept in the session",
    all(s.count('d->gobY = d->gobC = GOB_TURING;') == 1 and 'gob_layout_for' not in s and s.count('gob_untile_plane(d->gobY') == 1 for s in (av1, vp9)))
arm("H.264 keeps Blackwell's layout", 'gob_layout_for(rm_class(rm, RM_CLS_NVDEC), 1)' in (V/'src/dec.c').read_text())
arm("Blackwell alone gets the line buffer the public headers do not know, freed with the others",
    'if (d->blackwell) chan_mthd(c, 0, NVDEC_BLACKWELL_SET_LINE_BUF_OFFSET, 1, hi(d->lines.gpu));' in vp9 and 'if (d->blackwell) BUF(NVDEC_BLACKWELL_SET_LINE_BUF_OFFSET' in av1
    and all(s.count('&d->lines') == 2 for s in (av1, vp9)) and '#define NVDEC_BLACKWELL_SET_LINE_BUF_OFFSET 0x000004dcu' in (V/'src/nvdec_class.h').read_text())
arm("Blackwell refuses VP9 of more than 10 bits before it opens a channel", 0 < vp9.index('if (d->blackwell && bit_depth > 10)') < vp9.index('chan_create('))
H=(V/'src/nvdec_class.h').read_text()
arm("Blackwell is told the bit depth of AV1's references and where its second line area is, inside the buffer, and only Blackwell",
    av1.count('NVDEC_BLACKWELL_AV1_REF_DEPTH(s->bit_depth)') == 1 and av1.count('NVDEC_BLACKWELL_AV1_INTER_LINES_WORD') == 1 and
    'memset(ps, 0, sizeof *ps + 256);\n    if (d->blackwell) {\n        ps->reserved_stat = ' in av1 and
    '#define NVDEC_BLACKWELL_AV1_LINE_BUF_SIZE(w) (2 * NVDEC_BLACKWELL_LINE_BUF_SIZE(w))' in H and '#define NVDEC_BLACKWELL_AV1_INTER_LINES(w) NVDEC_BLACKWELL_LINE_BUF_SIZE(w)' in H
    and '&d->lines, d->blackwell ? NVDEC_BLACKWELL_AV1_LINE_BUF_SIZE(W)' in av1)
arm("the push buffer starts over after every picture although Blackwell never writes GPGet back",
    all(s.count('    chan_done(c);') == 1 and s.index('no completion') < s.index('    chan_done(c);') for s in (av1, vp9)))
arm("a picture the engine ends with an error is submitted once more, and a second error stands",
    av1.count('goto submit;') == 1 and av1.count('again = true;') == 1 and 'if (d->blackwell && !again && (st->error_status)) {' in av1 and
    0 < av1.find('goto submit;') < av1.find('if (d->blackwell && st->error_status) { fprintf(stderr, "av1dec: decode error') < av1.find('// reference update (7.20)'))
arm("references of another size are refused on Blackwell, not predicted from unscaled", all(s.count('reference of another size') == 1 for s in (av1, vp9)))
arm("Blackwell is told the bit depth of VP9's references, and only Blackwell", vp9.count('reserved1') == 1 and
    'if (d->blackwell) ps->reserved1[NVDEC_BLACKWELL_VP9_REF_DEPTH_BYTE] = NVDEC_BLACKWELL_VP9_REF_DEPTH(f->bit_depth);' in vp9
    and '#define NVDEC_BLACKWELL_VP9_REF_DEPTH(depth) ((unsigned char)(((depth) - 8) << 2))' in (V/'src/nvdec_class.h').read_text())
arm("an AV1 error on Blackwell is reported, not hidden behind the previous picture", 'if (d->blackwell && st->error_status)' in av1)
arm("registration: Blackwell stays H.264-only; VP9, AV1 and HEVC each have a switch, also in the plugin's own registration",
    'const bool h264Only = gNvencvtGpu == 4 || avcOnly;' in reg and '(!h264Only || blackwellVp9) && !getenv("NVENCVT_NO_VP9DEC")' in reg
    and 'if (avcOnly && !blackwellVp9 && !blackwellHevc) {' in reg and 'nvdec_class_av1(nvcls, blackwellAv1)' in reg
    and 'nvdec_blackwell_optin(getenv("NVENCVT_BLACKWELL_VP9DEC"))' in reg)
hevc=(V/'src/hevcdec.c').read_text(); vt=(V/'vt/nvencvt_dec.c').read_text()
arm("HEVC on Blackwell: 4:2:2 and 4:4:4 alone, 8 and 10 bits, below the regular decoder (1000); on in the plugin's own registration, with a switch",
    "gHevcRext = avcOnly ? nvdec_blackwell_unless_off(hevcSwitch) && !getenv(\"NVMTL_NO_NVDEC_HEVC\")" in reg and
    ": gNvencvtGpu == 4 && nvdec_blackwell_optin(hevcSwitch);" in reg and "if (!blackwellHevc && !getenv(\"NVENCVT_NO_HEV1\"))" in reg and
    "const int below = blackwellHevc ? 900 : rating;" in reg and "(cf == 3 || cf == (gHevcRext ? 2 : 1)) && (depth == 8 || depth == 10)" in vt and
    "(!h264Only || blackwellHevc) && !getenv(\"NVENCVT_NO_HEVCDEC\")" in reg and "const int deepest = d->blackwell ? 10 : 12;" in hevc and
    "(chroma_format == 2 && !d->blackwell) || bit_depth > deepest" in hevc)
arm("HEVC on Blackwell has the line buffer, its second area and the depth of the references; the push buffer starts over; errors are reported",
    "if (d->blackwell) chan_mthd(c, 0, NVDEC_BLACKWELL_SET_LINE_BUF_OFFSET, 1, hi(d->lines.gpu));" in hevc and hevc.count("&d->lines") == 2 and
    "ps->reserved7 = NVDEC_BLACKWELL_HEVC_REF_DEPTH(sps->bit_depth_luma);" in hevc and hevc.count("NVDEC_BLACKWELL_HEVC_INTER_LINES_WORD") == 1 and
    "memset(ps, 0, sizeof *ps + 256);" in hevc and hevc.index("no completion") < hevc.index("    chan_done(c);") < hevc.index("if (d->blackwell && d->err_status)")
    and "#define NVDEC_BLACKWELL_HEVC_REF_DEPTH(depth) ((unsigned short)(((depth) - 8) << 2))" in H)
arm("damaged HEVC on Blackwell keeps one picture per sample: references stood in for, pictures with an error replaced, never more than eight in a row",
    "const bool stand = d->blackwell && !hevc_is_irap(s->nal_type);" in hevc and "const int from = ++d->bad_run <= BAD_RUN ? nearest(d, poc, surf) : -1;" in hevc
    and "if (from < 0) return -1;" in hevc and "} else d->bad_run = 0;" in hevc and "++d->bad_run > BAD_RUN) return -1;" in hevc and "enum { BAD_RUN = 8 };" in hevc
    and "if (d->blackwell && r <= 0 && d->damaged) {" in vt)
arm("NEG: HEVC, MPEG and the other codecs are still gated by h264Only", reg.count('!h264Only') >= 3)
print("""Measured on an RTX 5080: VP9, AV1 and HEVC 4:2:2 / 4:4:4, 8 and 10 bits, bit-exact (see nvdec_class.h). OPEN: references of another size,
VP9 beyond 10 bits.""")
print("FAILED" if F else "all ok"); sys.exit(1 if F else 0)
