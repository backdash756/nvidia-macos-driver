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
int main(void) {
    assert(nvdec_class_av1(0xc7b0, 0) && nvdec_class_av1(0xc9b0, 0));          // GA10x and Ada: always
    assert(!nvdec_class_av1(0xc4b0, 0) && !nvdec_class_av1(0xc4b0, 1));        // Turing: never
    assert(!nvdec_class_av1(0xc6b0, 1));                                       // GA100: never
    assert(!nvdec_class_av1(0xcfb0, 0));                                       // Blackwell: not by default
    assert(nvdec_class_av1(0xcfb0, 1));                                        // Blackwell: with the opt-in
    assert(!nvdec_class_av1(0, 1));                                            // no class (RM answered 0): none
    assert(nvdec_class_blackwell(0xcfb0) && !nvdec_class_blackwell(0xc9b0));
    puts("class gate ok"); return 0;
}'''
with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d); (d/'t.c').write_text(t)
    subprocess.run(['clang','-std=c11','-Wall','-Werror',f'-I{V}/src',str(d/'t.c'),'-o',str(d/'t')],check=True)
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
arm("Blackwell is told the bit depth of VP9's references, and only Blackwell", vp9.count('reserved1') == 1 and
    'if (d->blackwell) ps->reserved1[NVDEC_BLACKWELL_VP9_REF_DEPTH_BYTE] = NVDEC_BLACKWELL_VP9_REF_DEPTH(f->bit_depth);' in vp9
    and '#define NVDEC_BLACKWELL_VP9_REF_DEPTH(depth) ((unsigned char)(((depth) - 8) << 2))' in (V/'src/nvdec_class.h').read_text())
arm("an AV1 error on Blackwell is reported, not hidden behind the previous picture", 'if (d->blackwell && st->error_status)' in av1)
arm("registration: Blackwell stays H.264-only; VP9 and AV1 each have a switch, also in the plugin's own registration",
    'const bool h264Only = gNvencvtGpu == 4 || avcOnly;' in reg and '(!h264Only || blackwellVp9) && !getenv("NVENCVT_NO_VP9DEC")' in reg
    and 'if (avcOnly && !blackwellVp9) {' in reg and 'nvdec_class_av1(nvcls, blackwellAv1)' in reg
    and 'nvdec_blackwell_optin(getenv("NVENCVT_BLACKWELL_VP9DEC"))' in reg)
arm("NEG: HEVC, MPEG and the other codecs are still gated by h264Only", reg.count('!h264Only') >= 3)
print("""Measured on an RTX 5080: VP9 8-bit bit-exact (see nvdec_class.h). OPEN: AV1 pictures with references wider than about 512
pixels, VP9 beyond 10 bits.""")
print("FAILED" if F else "all ok"); sys.exit(1 if F else 0)
