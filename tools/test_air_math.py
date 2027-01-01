#!/usr/bin/env python3
"""nvmtl_air_math: precise math calls go to functions that keep Metal's bounds, fma stays one operation (NM-PRECISE-MATH).

Runs the shipped text and SPIR-V rewrites on hand-written input. The accuracy itself is measured on a GPU (see the handover)."""
import pathlib
import re
import struct
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
P = ROOT / "plugin"
fails = 0


def check(what, ok, more=""):
    global fails
    fails += not ok
    print(("ok   " if ok else "FAIL ") + what + ("" if ok else f"  [{more}]"))


tmp = tempfile.TemporaryDirectory()
D = pathlib.Path(tmp.name)
(D / "h.m").write_text(r'''
#import "nvmtl_air_math.h"
int main(int c, char **v) { @autoreleasepool {
    NSData *d = [NSFileHandle.fileHandleWithStandardInput readDataToEndOfFile];
    if (!strcmp(v[1], "spv")) { size_t n = 0; uint8_t *o = nvmtl_spirv_exact_fma(d.bytes, d.length, &n); if (!o) return 3; fwrite(o, 1, n, stdout); free(o); return 0; }
    NSString *s = [[NSString alloc] initWithData:d encoding:4];
    if (!strcmp(v[1], "fma")) return nvmtl_air_exact_fma_wanted(s.UTF8String) ? 0 : 3;
    if (!strcmp(v[1], "tag")) { printf("%s", nvmtl_air_math_tag(s).UTF8String ?: "-"); return 0; }
    NSString *o = nvmtl_air_math(s); if (o == s) return 3; fputs(o.UTF8String, stdout); return 0; } }
''')
cc = subprocess.run(["xcrun", "clang", "-arch", "x86_64", "-fobjc-arc", "-Wall", "-Werror", "-fsanitize=address,undefined", "-I", str(P),
                     str(D / "h.m"), str(P / "nvmtl_air_math.m"), "-framework", "Foundation", "-o", str(D / "h")], capture_output=True, text=True)
check("nvmtl_air_math.m compiles on its own without a warning", cc.returncode == 0, cc.stderr[:600])


def run(mode, data):
    r = subprocess.run([str(D / "h"), mode], input=data if isinstance(data, bytes) else data.encode(), capture_output=True)
    assert r.returncode in (0, 3), r.stderr.decode()[:800]
    return r.stdout if r.returncode == 0 else None


HEAD = "target triple = \"air64-apple-macosx15.0.0\"\n\n"
TAIL = "\nattributes #0 = { nounwind }\n!air.kernel = !{}\n"
fast = HEAD + "define void @k(float %x) {\n  %1 = tail call fast float @air.fast_sin.f32(float %x) #0\n  ret void\n}\n\ndeclare float @air.fast_sin.f32(float) #0\n" + TAIL
check("fast math is left alone, to the byte", run("text", fast) is None)
precise = (HEAD + "define void @k(float %x, <3 x float> %v, half %h, ptr %p) {\n"
           "  %1 = tail call float @air.sin.f32(float %x) #0\n  %2 = tail call <3 x float> @air.pow.v3f32(<3 x float> %v, <3 x float> %v) #0\n"
           "  %3 = tail call half @air.asinh.f16(half %h) #0\n  %4 = call <3 x float> @air.sincos.v3f32(<3 x float> %v, ptr nonnull %p) #0\n"
           "  %5 = tail call float @air.fma.f32(float %x, float %x, float %x) #0\n  ret void\n}\n\n"
           "declare float @air.sin.f32(float) local_unnamed_addr #0\n\ndeclare <3 x float> @air.pow.v3f32(<3 x float>, <3 x float>) local_unnamed_addr #0\n\n"
           "declare half @air.asinh.f16(half) local_unnamed_addr #0\n\ndeclare <3 x float> @air.sincos.v3f32(<3 x float>, ptr writeonly captures(none)) local_unnamed_addr #0\n\n"
           "declare float @air.fma.f32(float, float, float) local_unnamed_addr #0\n" + TAIL)
out = run("text", precise).decode()
defined = re.findall(r"^define [^@]*@([\w.]+)\(", out, re.M)
declared = re.findall(r"^declare [^@]*@([\w.]+)\(", out, re.M)
tables = re.findall(r"^@([\w.]+) =", out, re.M)
used = set(re.findall(r"@([\w.]+)\(", out)) | set(re.findall(r"addrspace\(2\) @([\w.]+)", out))
check("nothing precise is left for the translator", not re.search(r"@air\.(sin|pow|asinh|sincos)\.", out))
check("every name is defined or declared once, and none is missing",
      len(set(defined + declared + tables)) == len(defined + declared + tables) and used <= set(defined + declared + tables),
      sorted(used - set(defined + declared + tables)) or "twice")
check("only what is used is added", "nmp.tan" not in defined and {"nmp.sin", "nmp.cos", "nmp.pow", "nmp.log", "nmp.redbig", "nmp.kTwoOverPi"} <= set(defined + tables), defined)
check("the definitions stand before the attributes", out.index("@nmp.sin(float") < out.index("attributes #0"))
check("half goes through float, three lanes are stored with their alignment", "fpext half %x to float" in out and "store <3 x float> %cos.v.2, ptr %p, align 16" in out)
tag = run("tag", out).decode()
check("a changed text has a tag and is not changed again", re.fullmatch(r"[0-9a-f]{8}", tag) and run("tag", precise) == b"-" and run("text", out) is None, tag)
other = precise.replace("ptr writeonly captures(none)", "ptr addrspace(3) writeonly")
check("sincos into another address space stays as it is", "@air.sincos.v3f32(" in run("text", other).decode())

FMA = "  %1 = tail call FLAGfloat @air.fma.f32(float %x, float %x, float %x) #0\n"
decl = "declare float @air.fma.f32(float, float, float) #0\n"
check("fma without flags is wanted, with flags or only declared it is not",
      run("fma", FMA.replace("FLAG", "") + decl) is not None and run("fma", FMA.replace("FLAG", "fast ") + decl) is None
      and run("fma", FMA.replace("FLAG", "nnan nsz ") + decl) is None and run("fma", decl) is None
      and run("fma", "  %1 = call <2 x float> @air.fma.v2f32(") is not None)
text = HEAD + "define void @k(float %x) {\n" + FMA.replace("FLAG", "") + "  ret void\n}\n" + decl + TAIL
check("a text with such an fma alone only gets the comment line", run("text", text).decode().split("\n", 1)[1] == text)

op = lambda code, *w: [(len(w) + 1) << 16 | code, *w]
glsl = list(struct.unpack("<4I", b"GLSL.std.450\0\0\0\0"))


def module(controls2, extra=()):
    w = [0x07230203, 0x10600, 0, 20, 0] + op(17, 1) + (op(17, 6029) if controls2 else []) + op(11, 1, *glsl) + op(71, 9, 42) + list(extra)
    return w + op(22, 2, 32) + op(12, 2, 7, 1, 50, 3, 4, 5) + op(12, 2, 8, 1, 50, 3, 4, 5) + op(12, 2, 10, 1, 13, 3) + op(12, 2, 9, 1, 50, 3, 4, 5)


pack = lambda w: struct.pack(f"<{len(w)}I", *w)
for c2, want in ((False, op(71, 7, 42) + op(71, 8, 42)), (True, op(71, 7, 40, 0) + op(71, 8, 40, 0))):
    w = module(c2)
    at = w.index(3 << 16 | 71) + 3
    check(f"both unmarked Fma get their mark after the decorations, nothing else changes ({'float controls 2' if c2 else 'NoContraction'})",
          run("spv", pack(w)) == pack(w[:at] + want + w[at:]))
check("nothing to mark, a cut module and no SPIR-V give nothing", run("spv", pack(module(False, op(71, 7, 42) + op(71, 8, 42)))) is None
      and run("spv", pack(module(False)[:-3])) is None and run("spv", b"abcd" * 9) is None)

load = (P / "NVMTLLibraryLoad.m").read_text()
check("every text the library hands out goes through it", load.count("nvmtl_air_text_made(nvmtl_air_math_text(") == 3 and load.count("nvmtl_air_text_made(") == 4)
check("the cache entry of a changed text has another name", "nvmtl_air_math_tag(ll); if (math) stage" in load)
source, inc = (P / "nvmtl_air_math.metal").read_text(), (P / "nvmtl_air_math.inc").read_text()
names = {m.replace("nmp_", "nmp.") for m in re.findall(r"^F (nmp_\w+)\(", source, re.M)} | {"nmp.redbig"}
check("the .inc file holds the functions of the .metal file", names == set(re.findall(r'define internal float @(nmp\.\w+)\(', inc)), names)
print(f"{fails} failed")
raise SystemExit(bool(fails))
