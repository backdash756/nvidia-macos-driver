#!/usr/bin/env python3
"""The choice between the two H.264 decoders (vendor/nvenc/vt/nvencvt_choice.h), and parsers that sessions do not share.

The regular decoder may only get streams it decodes right. Each arm gives the shipped check functions one parameter set or access
unit and compares the answer. The last arms run the parser on four threads: with its bit reader in static storage, sessions of a
process read each other's headers."""
import pathlib, re, subprocess, sys, tempfile
root = pathlib.Path(__file__).resolve().parents[1]
V = root / 'vendor/nvenc'
choice = (V / 'vt/nvencvt_choice.h').read_text(); dec = (V / 'vt/nvencvt_dec.c').read_text()

def ue(v): z = (v + 1).bit_length() - 1; return '0' * z + format(v + 1, 'b')
def nal(head, *parts):
    s = ''.join(parts) + '1'; s += '0' * (-len(s) % 8)
    out, zeros = bytearray([head]), 0
    for b in (int(s[i:i + 8], 2) for i in range(0, len(s), 8)):
        if zeros >= 2 and b <= 3: out.append(3); zeros = 0
        zeros = zeros + 1 if b == 0 else 0
        out.append(b)
    return bytes(out)

def sps(profile=100, constraints=0, chroma=1, depth=0, scaling=False, gaps=0, w=80, h=45, mbs_only=1, crop=None, full=None):
    high = ue(chroma) + ue(depth) + ue(depth) + '0' + ('1' + '0' * 8 if scaling else '0') if profile in (100, 110, 122) else ''
    vui = '0' if full is None else '1' + '00' + '1' + '101' + str(full) + '0' + '0' * 6
    return nal(0x67, format(profile, '08b'), format(constraints, '08b'), format(40, '08b'), ue(0), high, ue(0), ue(0), ue(0), ue(4), str(gaps),
               ue(w - 1), ue(h - 1), str(mbs_only), '' if mbs_only else '1', '1', '1' + ''.join(ue(x) for x in crop) if crop else '0', vui)
def pps(scaling=False): return nal(0x68, ue(0), ue(0), '0', '0', ue(0), ue(3), ue(0), '0', '00', ue(0), ue(0), ue(0), '000', '01' + '0' * 6 + ue(0) if scaling else '')
def slice_(num=0, idr=False, ref=1, first=0, mmco='0', long_term=0, kind=None):
    t = 7 if idr else 5
    return nal((ref << 5) | (kind or (5 if idr else 1)), ue(first), ue(t), ue(0), format(num, '04b'), ue(0) if idr else '', '0000', '' if idr else '00',
               ('0' + str(long_term) if idr else mmco) if ref else '', ue(0), '1010')
def unit(*nals): return b''.join(len(n).to_bytes(4, 'big') + n for n in nals)
def arr(b): return '(const uint8_t[]){' + ','.join(map(str, b)) + '},' + str(len(b))

OK = None
sets = [  # what the stream says, the answer
    (sps(), pps(), OK), (sps(77), pps(), OK), (sps(66, 0x40), pps(), OK), (sps(full=0), pps(), OK), (sps(w=256, h=256), pps(), OK), (sps(crop=(0, 0, 0, 4)), pps(), OK),
    (sps(66), pps(), 'profile'), (sps(110), pps(), 'profile'), (sps(88), pps(), 'profile'), (sps(chroma=0), pps(), 'not 8-bit 4:2:0'), (sps(depth=2), pps(), 'not 8-bit 4:2:0'),
    (sps(mbs_only=0), pps(), 'interlaced'), (sps(scaling=True), pps(), 'scaling matrices'), (sps(full=1), pps(), 'full range'), (sps(gaps=1), pps(), 'frame_num gaps'),
    (sps(crop=(1, 0, 0, 0)), pps(), 'cropped left or top'), (sps(w=257), pps(), 'size'), (sps(h=257), pps(), 'size'), (sps(w=1, h=1), pps(), 'size')]
idr = slice_(idr=True)
units = [  # the previous reference's frame_num, the access unit, the answer
    (-1, unit(idr), OK), (-1, unit(slice_(3)), 'start without an IDR picture'), (3, unit(slice_(3, ref=0)), OK), (3, unit(slice_(4)), OK), (15, unit(slice_(0)), OK),
    (3, unit(slice_(5)), 'frame_num gap'), (3, unit(slice_(2)), 'frame_num gap'), (3, unit(slice_(4), slice_(4, first=40)), OK), (3, unit(slice_(4, first=40), slice_(4)), 'slice order'),
    (3, unit(slice_(4), slice_(4)), 'slice order'), (3, unit(slice_(4), slice_(5, first=40)), 'two pictures in a sample'), (3, unit(slice_(4, mmco='1' + ue(1) + ue(0) + ue(0))), OK),
    (3, unit(slice_(4, mmco='1' + ue(6) + ue(0) + ue(0))), 'long-term reference'), (3, unit(slice_(4, mmco='1' + ue(4) + ue(1) + ue(0))), 'long-term reference'),
    (-1, unit(slice_(idr=True, long_term=1)), 'long-term reference'), (3, unit(slice_(4, kind=2)), 'NAL unit type'), (3, unit(slice_(4, kind=20)), 'NAL unit type'),
    (3, unit(*[slice_(4, first=n) for n in range(41)]), 'slices'), (3, unit(b'\x06\x05\x01\x00\x80', slice_(4)), OK), (3, unit(sps(w=90), slice_(4)), 'new parameter sets in a picture'), (3, b'', OK)]

body = re.search(r'(static const char \*choice_sps\(.*?\n\}\n)', choice, re.S).group(1)
body2 = re.search(r'(static const char \*choice_picture\(.*?\n\}\n)', choice, re.S).group(1)
def text(s): return 'NULL' if s is None else f'"{s}"'
prog = '''#include "h264parse.c"
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
enum { CHOICE_MAX_SLICES = 40 };
typedef struct { H264Params *pp; int nalLen, prevRef; bool tooLong; } Choice;
static bool choice_known_set(Choice *c, const uint8_t *n, size_t l) { (void)c; (void)n; (void)l; return false; }
''' + body + body2 + '''
static int fails;
static void arm(const char *what, int n, const char *got, const char *want) { const int ok = got == want || (got && want && !strcmp(got, want)); if (!ok) { printf("FAIL  %s %d: %s, want %s\\n", what, n, got ? got : "right", want ? want : "right"); fails++; } }
static H264Params P; static const uint8_t *U; static size_t UN; static H264Slice want; static int bad;
static void *reader(void *a) { H264Params *p = a; for (int i = 0; i < 40000; i++) { H264Slice s; memset(&s, 0, sizeof s);
    if (h264_parse_slice_header(p, U, UN - (size_t)0, &s) || s.frame_num != want.frame_num || s.slice_type != want.slice_type) __sync_fetch_and_add(&bad, 1); } return NULL; }
static void *other(void *a) { H264Params *p = a; for (int i = 0; i < 40000; i++) { H264Slice s; h264_parse_slice_header(p, ''' + arr(slice_(idr=True)) + ''', &s); } return NULL; }
int main(void) {
''' + ''.join(f'  memset(&P, 0, sizeof P); if (h264_parse_sps(&P, {arr(a)})) arm("SPS", {n}, "refused", NULL); else {{ h264_parse_pps(&P, {arr(b)}); arm("SPS", {n}, choice_sps(&P.sps[0]), {text(w)}); }}\n' for n, (a, b, w) in enumerate(sets)) + f'''
  memset(&P, 0, sizeof P); h264_parse_sps(&P, {arr(sps())}); h264_parse_pps(&P, {arr(pps())});
  H264Slice f; Choice c = {{ &P, 4, -1, false }};
''' + ''.join(f'  c.prevRef = {p}; arm("access unit", {n}, choice_picture(&c, {arr(u or b"x")[:-1 if not u else None]}{"0" if not u else ""}, &f), {text(w)});\n' for n, (p, u, w) in enumerate(units)) + f'''
  c.tooLong = true; arm("IDR after a GOP too long to keep", 0, choice_picture(&c, {arr(unit(idr))}, &f), "long GOP");
  static const uint8_t u[] = {{{",".join(map(str, slice_(9)))}}}; U = u; UN = sizeof u; h264_parse_slice_header(&P, U, UN, &want);
  pthread_t t[4]; for (int i = 0; i < 4; i++) pthread_create(t + i, NULL, i & 1 ? other : reader, &P); for (int i = 0; i < 4; i++) pthread_join(t[i], NULL);
  if (bad) {{ printf("FAIL  %d headers read wrong while another thread parsed\\n", bad); fails++; }}
  printf("%d failed\\n", fails); return fails != 0;
}}
'''
with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d); (d / 't.c').write_text(prog)
    subprocess.run(['clang', '-arch', 'x86_64', '-O1', '-w', '-I', V / 'src', d / 't.c', '-o', d / 't'], check=True)
    r = subprocess.run([d / 't'], capture_output=True, text=True); print(r.stdout, end='')
    if r.returncode: sys.exit('H.264 choice: FAIL')

shared = [f'{p.name}: {l.strip()[:80]}' for p in sorted((V / 'src').glob('*parse*.c')) + [V / 'src/rm.c', V / 'src/av1dec.c', V / 'src/dec.c', V / 'src/hevcdec.c', V / 'src/vp9dec.c']
          for l in p.read_text().splitlines() if re.match(r'\s+static (?!const |_Thread_local |inline )[\w ]+ \**\w+(\[[^\]]*\])*(, \w+(\[[^\]]*\])*)*;', l)]
if shared: sys.exit('H.264 choice: FAIL, buffers that sessions share: ' + '; '.join(shared))

# an error in startSession is what makes VideoToolbox take the next decoder, so the choice has to be the first it asks and ours the second
for what, ok in {
    'refusal before the regular decoder is made': re.search(r'if \(why\) \{[^}]*return kVTVideoDecoderUnsupportedDataFormatErr; \}\n    OSStatus st = gRegularFactory', choice),
    'rated above ours': 'const int above = rating + 10;' in dec and 'if (avcOnly && choice_wanted() && choice_find_regular())' in dec,
    'ours stays registered': 'DECODER_ID_CHOICE' in dec and dec.count('if (avcOnly && choice_wanted()') == 1,
    'the decode service keeps ours': 'strncmp(getprogname(), "VTDecoderXPCService", 19) || getenv("NVENCVT_H264_CHOICE_SERVICE")' in choice,
    'a switch to turn it off': 'if (getenv("NVENCVT_NO_H264_CHOICE")) return false;' in choice,
    'only the library beside this one, if already loaded': 'RTLD_NOLOAD' in choice}.items():
    if not ok: sys.exit(f'H.264 choice: FAIL, {what}')
print('H.264 choice: PASS')
