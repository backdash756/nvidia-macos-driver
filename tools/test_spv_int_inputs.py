#!/usr/bin/env python3
"""nvmtl_spv_int_inputs: float vertex inputs fed with 32-bit integers become integer inputs plus a conversion.

Compiles the header on its own and runs it on hand-assembled modules; spirv-val checks the results when it is installed."""
import pathlib, shutil, struct, subprocess, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]; bad = []
def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"\n     {detail}"))
    if not ok: bad.append(name)
HARNESS = r'''
#include <stdio.h>
#include "nvmtl_spv_int_inputs.h"
int main(int c, char **v) { static uint32_t w[4096]; uint8_t want[32] = {0}; size_t n = fread(w, 4, 4096, stdin), m = 0; (void)c;
    for (int i = 0; v[1][i]; i++) want[i] = (uint8_t)(v[1][i] - '0');
    uint32_t *o = malloc(n * 4); memcpy(o, w, n * 4);   /* exact allocation: reads past the module are seen by the sanitizer */
    uint32_t *r = nvmtl_spv_int_inputs(o, n, want, &m); free(o); if (!r) return 3;
    fwrite(r, 4, m, stdout); free(r); return 0; }
'''
tmp = tempfile.TemporaryDirectory(); D = pathlib.Path(tmp.name); (D / "h.c").write_text(HARNESS); EXE = D / "h"
cc = subprocess.run(["xcrun", "clang", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined", "-I", str(ROOT / "plugin"), str(D / "h.c"), "-o", str(EXE)], capture_output=True, text=True)
check("the header compiles on its own without a warning", cc.returncode == 0, cc.stderr[:600])
if cc.returncode: sys.exit(1)
def op(code, *a): return [(len(a) + 1) << 16 | code, *a]
def text(s): b = s.encode() + b"\0"; b += b"\0" * (-len(b) % 4); return list(struct.unpack(f"<{len(b) // 4}I", b))
# ids: 1 main, 2 in0 (vec3, location 0), 3 in1 (float, location 1), 4 position, 5 void, 6 fn type, 7 float, 8 vec3, 9 vec4,
# 10 Input vec3, 11 Input float, 12 Output vec4, 13 label, 14.. results
def module(body=None, types=()):
    m = op(17, 1) + op(14, 0, 1) + op(15, 0, 1, *text("main"), 2, 3, 4) + op(71, 2, 30, 0) + op(71, 3, 30, 1) + op(71, 4, 11, 0)
    m += op(19, 5) + op(33, 6, 5) + op(22, 7, 32) + op(23, 8, 7, 3) + op(23, 9, 7, 4) + sum(types, []) + op(32, 10, 1, 8) + op(32, 11, 1, 7) + op(32, 12, 3, 9)
    m += op(59, 10, 2, 1) + op(59, 11, 3, 1) + op(59, 12, 4, 3) + op(54, 5, 1, 0, 6) + op(248, 13)
    m += body if body is not None else op(61, 8, 14, 2) + op(61, 7, 15, 3) + op(80, 9, 16, 14, 15) + op(62, 4, 16)
    return [0x07230203, 0x00010300, 0, 32, 0] + m + op(253) + op(56)
def run(words, want):
    r = subprocess.run([str(EXE), want], input=struct.pack(f"<{len(words)}I", *words), capture_output=True)
    if r.returncode: return r.returncode, [], r.stderr.decode()[:400]
    w = struct.unpack(f"<{len(r.stdout) // 4}I", r.stdout); out = []; i = 5
    while i < len(w): n = w[i] >> 16; out.append((w[i] & 0xffff, *w[i + 1:i + n])); i += n
    return 0, [w[3], out, r.stdout], ""
VAL = shutil.which("spirv-val")
def valid(raw): return not VAL or subprocess.run([VAL, "--target-env", "vulkan1.2", "-"], input=raw, capture_output=True).returncode == 0
def convert(words, want, label):
    rc, res, err = run(words, want); check(f"{label}: rewritten", rc == 0, err or rc)
    if rc: return None
    bound, ins, raw = res; seen = set(); order = True; types = []
    for o in ins:
        if o[0] in (21, 22, 23, 32): order &= all(x in seen for x in (o[2:3] if o[0] == 23 else o[3:4] if o[0] == 32 else ())); types.append((o[0], *o[2:])); seen.add(o[1])
        if o[0] == 59: order &= o[1] in seen; seen.add(o[2])
    check(f"{label}: every type stands before its use, none twice, ids below the bound", order and len(types) == len(set(types)) and valid(raw) and max(o[2] for o in ins if o[0] in (59, 61, 111, 112)) < bound, types)
    return ins
ins = convert(module(), "10", "a signed vec3")
if ins:
    ints = {o[1]: o[3] for o in ins if o[0] == 21}; vec = {o[1]: o[2] for o in ins if o[0] == 23 and o[2] in ints}
    load = [o for o in ins if o[0] == 61 and o[3] == 2]; conv = [o for o in ins if o[0] == 111]
    check("a signed vec3: loaded as int3, converted into the old result", len(load) == 1 and load[0][1] in vec and conv == [(111, 8, 14, load[0][2])] and list(ints.values()) == [1], ins)
    check("a signed vec3: the other input keeps its type", (61, 7, 15, 3) in ins and (59, 11, 3, 1) in ins, ins)
ins = convert(module(), "12", "signed vec3 and unsigned scalar")
if ins: check("signed vec3 and unsigned scalar: one conversion each", [o[0] for o in ins if o[0] in (111, 112)] == [111, 112] and sorted(o[3] for o in ins if o[0] == 21) == [0, 1], ins)
ins = convert(module(types=(op(21, 20, 32, 1), op(23, 21, 20, 3))), "10", "integer types already there")
if ins: check("integer types already there: they are used", [o for o in ins if o[0] == 21] == [(21, 20, 32, 1)] and any(o[0] == 61 and o[1] == 21 for o in ins), ins)
check("nothing asked for: no new module", run(module(), "00")[0] == 3)
check("a location the shader does not read: no new module", run(module(), "0001")[0] == 3)
chain = op(65, 11, 14, 2, 20) + op(61, 7, 15, 14)
check("an input read through an access chain is left alone", run(module(chain, (op(21, 19, 32, 0), op(43, 19, 20, 1))), "10")[0] == 3)
w = module(); check("a truncated module is refused", all(run(w[:n], "11")[0] in (0, 3) for n in range(0, len(w), 3)) and run(w[:60], "11")[0] == 3)
print(f"{len(bad)} failed{'' if VAL else ' (spirv-val not installed: structure checked only)'}"); sys.exit(1 if bad else 0)
