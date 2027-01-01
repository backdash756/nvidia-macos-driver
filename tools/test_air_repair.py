#!/usr/bin/env python3
"""nvmtl_air_repair: AIR texts the translator refuses, or expands into many more texture reads, are rewritten.

Compiles plugin/nvmtl_air_repair.m with a small harness and runs its rules on hand-written AIR."""
import pathlib, re, subprocess, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]
LOAD = (ROOT / "plugin/NVMTLLibraryLoad.m").read_text()
bad = []
def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"\n     {detail}"))
    if not ok: bad.append(name)
HARNESS = r'''
#import "nvmtl_air_repair.h"
int main(int c, char **v) { @autoreleasepool {
    NSString *ll = [NSString stringWithContentsOfFile:@(v[2]) encoding:4 error:nil], *out = nil;
    if (!strcmp(v[1], "pair")) out = nvmtl_air_pair_selects(ll);
    else if (!strcmp(v[1], "knows")) return nvmtl_air_repair_knows(v[3]) ? 0 : 3;
    else out = nvmtl_air_repair(ll, @(v[3]));
    if (!out) return 3;
    fputs(out.UTF8String, stdout); return 0; } }
'''
tmp = tempfile.TemporaryDirectory(); D = pathlib.Path(tmp.name); (D / "h.m").write_text(HARNESS); EXE = D / "h"
cc = subprocess.run(["xcrun", "clang", "-arch", "x86_64", "-fobjc-arc", "-Wall", "-Werror", "-I", str(ROOT / "plugin"), str(D / "h.m"), str(ROOT / "plugin/nvmtl_air_repair.m"), "-framework", "Foundation", "-o", str(EXE)], capture_output=True, text=True)
check("nvmtl_air_repair.m compiles on its own without a warning", cc.returncode == 0, cc.stderr[:600])
if cc.returncode: sys.exit(1)
def run(mode, text, *a):
    (D / "t.ll").write_text(text); r = subprocess.run([str(EXE), mode, str(D / "t.ll"), *a], capture_output=True, text=True); return r.returncode, r.stdout
SAMPLER = "sampler operand is a pointer whose exact sampler state was not recovered"
CALL = "  %{r} = tail call fast {{ <4 x float>, i8 }} @air.sample_texture_2d.v4f32(ptr addrspace(1) {t}, ptr addrspace(2) {s}, <2 x float> %uv, i1 true, <2 x i32> zeroinitializer, i1 false, float 0.0, float 0.0, i32 0)\n"
def select_shader(n, extra="", tail=""):
    ps = ", ".join(f"ptr addrspace(1) %t{i}, ptr addrspace(2) %s{i}" for i in range(n))
    sw = " ".join(f"i32 {i}, label %b{i}" for i in range(1, n))
    return (f"define <4 x float> @pick({ps}, i32 %i, <2 x float> %uv) {{\nentry:\n  switch i32 %i, label %b0 [ {sw} ]\n"
        + "".join(f"b{i}:\n  br label %m\n" for i in range(n)) + "m:\n"
        + "  %t = phi ptr addrspace(1) " + ", ".join(f"[ %t{i}, %b{i} ]" for i in range(n)) + "\n"
        + "  %s = phi ptr addrspace(2) " + ", ".join(f"[ %s{i}, %b{i} ]" for i in range(n)) + "\n" + extra
        + CALL.format(r="x", t="%t", s="%s") + tail + "  %v = extractvalue { <4 x float>, i8 } %x, 0\n  ret <4 x float> %v\n}\n")
for n in (2, 9, 16, 31):
    rc, out = run("repair", select_shader(n), SAMPLER)
    calls = re.findall(r"@air\.sample_texture_2d\.v4f32\(ptr addrspace\(1\) %t(\d+), ptr addrspace\(2\) %s(\d+),", out)
    check(f"{n} texture/sampler pairs: one read for each pair, each texture with its own sampler", rc == 0 and [(int(a), int(b)) for a, b in calls] == [(i, i) for i in range(n)], out[:400])
    check(f"{n} pairs: the two pointer phis became one index phi that heads its block", "phi ptr" not in out and re.search(r"m:\n  %\S+pick = phi i32 \[ 0, %b0 \]", out), out[:400])
    check(f"{n} pairs: the last choice carries the original name", re.search(r"  %x = select i1 ", out), out[-400:])
check("33 pairs are left alone", run("repair", select_shader(33), SAMPLER)[0] == 3)
check("a selected pointer that is stored or passed on is left alone", run("repair", select_shader(4, "  call void @other(ptr addrspace(2) %s)\n  call void @other(ptr addrspace(1) %t)\n"), SAMPLER)[0] == 3)
check("the pair rewrite is offered for an accepted shader too", run("pair", select_shader(4))[0] == 0)
check("a shader that selects nothing is left alone", run("pair", "define void @f(ptr %a) {\n  ret void\n}\n")[0] == 3)
check("an unknown refusal is left alone", run("repair", select_shader(4), "no such rule")[0] == 3)
check("a module that ends inside a function is left alone", run("repair", select_shader(9).rstrip().rstrip("}"), SAMPLER)[0] == 3)
sel = "define <4 x i8> @f(ptr addrspace(2) %a, ptr addrspace(2) %b, i1 %c, i64 %i) {\n  %p = select i1 %c, ptr addrspace(2) %a, ptr addrspace(2) %b\n  %q = getelementptr inbounds i8, ptr addrspace(2) %p, i64 %i\n  %v = load <4 x i8>, ptr addrspace(2) %q, align 4\n  ret <4 x i8> %v\n}\n"
rc, out = run("repair", sel, "selected pointer load type mismatch")
check("a pointer picked between two buffers: both are loaded and the value is picked", rc == 0 and out.count(" = load <4 x i8>, ptr addrspace(2)") == 2 and "%v = select i1 %c, <4 x i8>" in out and "select i1 %c, ptr" not in out, out)
check("the same selection refused for a value it lost is rewritten alike", run("repair", sel, "native emitter: unknown SSA value %7")[1] == out)
check("a store through the picked pointer leaves the function alone", run("repair", sel.replace("  ret <4", "  store <4 x i8> %v, ptr addrspace(2) %q\n  ret <4"), "selected pointer load type mismatch")[0] == 3)
check("a volatile load leaves the function alone", run("repair", sel.replace("load <4", "load volatile <4"), "selected pointer load type mismatch")[0] == 3)
MISMATCH = "native emitter: reinterpret load bit width mismatch Vector(Float, 4) (128) vs Vector(Int(32), 2) (64)"
def uniform(t, index="3", mid=""):
    return (f"define {t} @u(ptr addrspace(2) %b, i32 %i) {{\n  %p = getelementptr <4 x float>, ptr addrspace(2) %b, i32 {index}\n  %q = bitcast ptr addrspace(2) %p to ptr addrspace(2)\n{mid}"
            f"  %v = load {t}, ptr addrspace(2) %q, align 8\n  ret {t} %v\n}}\n")
rc, out = run("repair", uniform("<2 x i32>"), MISMATCH)
check("an ivec2 in slot 3 of <4 x float> is loaded from its own slot 6", rc == 0 and re.search(r"(%\S+) = getelementptr <2 x i32>, ptr addrspace\(2\) %b, i32 6\n  %v = load <2 x i32>, ptr addrspace\(2\) \1, align 8", out), out)
rc, out = run("repair", uniform("<2 x i32>", "%i"), MISMATCH)
check("a slot chosen at run time is scaled", rc == 0 and re.search(r"(%\S+) = mul i32 %i, 2\n  (%\S+) = getelementptr <2 x i32>, ptr addrspace\(2\) %b, i32 \1\n  %v = load <2 x i32>, ptr addrspace\(2\) \2,", out), out)
rc, out = run("repair", uniform("<3 x i32>"), MISMATCH)
check("an ivec3 keeps the slot number: both strides are 16 bytes", rc == 0 and "getelementptr <3 x i32>, ptr addrspace(2) %b, i32 3\n" in out and " = mul " not in out, out)
check("a load of the slot's own width is left alone", run("repair", uniform("<4 x i32>"), MISMATCH)[0] == 3)
check("a volatile load of another width is left alone", run("repair", uniform("<2 x i32>").replace("load <", "load volatile <"), MISMATCH)[0] == 3)
check("the refusal is one the rules know", subprocess.run([str(EXE), "knows", str(D / "t.ll"), MISMATCH]).returncode == 0)
ms = ("define <4 x float> @m(ptr addrspace(1) %a, ptr addrspace(1) %b, i1 %c, i1 %one, <2 x i32> %p) {\nentry:\n  br i1 %c, label %l, label %r\nl:\n  br label %j\nr:\n  br label %j\nj:\n"
      "  %t = phi ptr addrspace(1) [ %a, %l ], [ %b, %r ]\n  br i1 %one, label %s, label %n\ns:\n  %x = tail call { <4 x float>, i8 } @air.read_texture_2d.v4f32(ptr addrspace(1) %t, <2 x i32> %p, i32 0, i32 1)\n  br label %e\n"
      "n:\n  %y = tail call { <4 x float>, i8 } @air.read_texture_2d_ms.v4f32(ptr addrspace(1) %t, <2 x i32> %p, i32 1, i32 1)\n  br label %e\ne:\n  %z = phi { <4 x float>, i8 } [ %x, %s ], [ %y, %n ]\n  %v = extractvalue { <4 x float>, i8 } %z, 0\n  ret <4 x float> %v\n}\n"
      "declare { <4 x float>, i8 } @air.read_texture_2d.v4f32(ptr addrspace(1), <2 x i32>, i32, i32)\n")
rc, out = run("repair", ms, "owned ImageFetch violates its image")
check("a selected multisample texture: every read is a multisample read of a parameter", rc == 0 and len(re.findall(r"call \{[^}]*\} @air\.read_texture_2d_ms\.v4f32\(ptr addrspace\(1\) %[ab],", out)) == 4 and "call { <4 x float>, i8 } @air.read_texture_2d.v4f32" not in out, out)
check("the multisample read is declared once", out.count("declare { <4 x float>, i8 } @air.read_texture_2d_ms.v4f32(") == 1, out)
FN = [("rotate", "<4 x i16>", "v4i16", ["<4 x i16>"] * 2), ("mul_hi.s", "i64", "i64", ["i64"] * 2), ("mad_sat.s", "i8", "i8", ["i8"] * 3), ("mad_sat.u", "<2 x i64>", "v2i64", ["<2 x i64>"] * 3), ("median3.u", "i32", "i32", ["i32"] * 3),
      ("clz", "<3 x i32>", "v3i32", ["<3 x i32>", "i1"]), ("reverse_bits", "i64", "i64", ["i64"]), ("insert_bits.u", "<2 x i64>", "v2i64", ["<2 x i64>", "<2 x i64>", "i32", "i32"]), ("nextafter", "float", "f32", ["float"] * 2), ("sinpi", "<4 x float>", "v4f32", ["<4 x float>"]), ("ldexp", "<2 x half>", "v2f16", ["<2 x half>", "<2 x i32>"])]
for op, t, suf, ps in FN:
    name = f"@air.{op}.{suf}("
    text = f"define {t} @f({', '.join(f'{p} %{chr(97 + i)}' for i, p in enumerate(ps))}) {{\n  %r = tail call {t} {name}{', '.join(f'{p} %{chr(97 + i)}' for i, p in enumerate(ps))})\n  ret {t} %r\n}}\ndeclare {t} {name}{', '.join(ps)})\n"
    rc, out = run("repair", text, f"air.{op}.{suf} is refused pi-scaled sine/cosine owned OpBitReverse")
    defined = set(re.findall(r"^define internal [^@]*(@[\w.]+)\(", out, re.M)); called = set(re.findall(r"call [^@\n]*(@[\w.]+)\(", out)); declared = set(re.findall(r"^declare [^@]*(@[\w.]+)\(", out, re.M))
    check(f"{op} {t}: defined once, and every callee is defined or declared", rc == 0 and name not in out and called <= defined | declared and len(defined) >= 1 and not re.search(r"[ (]T[ ,\n)]", out), out)
check("a form the translator has is left alone", run("repair", "declare i32 @air.rotate.i32(i32, i32)\n", "air.rotate.i32")[0] == 3)
check("refusals with a rule are known, others are not", run("knows", "", SAMPLER)[0] == 0 and run("knows", "", "unsupported Metal visible function reference")[0] == 3)
for fn in ("xlate", "xlate_sampler", "xlate_fc"):
    check(f"{fn} goes through the repair", re.search(r"\b%s = nvmtl_%s_repairing;" % (fn, fn), LOAD))
check("the application's own text is translated first", re.search(r"nvmtl_translate_repairing_text\([^{]*\{\n    const int rc = run\(ll, out, len, err, cap\);", LOAD))
check("shaders the pair rewrite may change have their own cache name in both places that build it", LOAD.count("nvmtl_spvcache_path(air, nvmtl_repair_cache_stage(ll, stage))") == 2 and "nvmtl_spvcache_path(air, stage)" not in LOAD)
# SIMD-group, quad-group and atomic functions without a lowering
def one(t, name, args, more=""):
    a = ", ".join(f"{x} %p{i}" for i, x in enumerate(args)); return f"define {t} @f({a}) {{\n  %r = tail call {t} @{name}({a}){more}\n  ret {t} %r\n}}\ndeclare {t} @{name}({', '.join(args)})\n"
for t, sfx in (("float", ".f32"), ("<4 x half>", ".v4f16"), ("i8", ".u.i8"), ("<3 x i32>", ".s.v3i32")):
    for name, args, lanes in (("quad_product", 1, 4), ("simd_product", 1, 32), ("simd_prefix_inclusive_product", 1, 32), ("quad_prefix_exclusive_sum", 1, 4), ("quad_broadcast_first", 1, 1)):
        rc, out = run("repair", one(t, f"air.{name}{sfx}", [t] * args), f"unrecognized AIR intrinsic family: air.{name}{sfx}")
        reads = len(re.findall(rf"call {re.escape(t)} @air\.{name[:4]}_shuffle{re.escape(sfx)}\(", out))
        check(f"{name}{sfx}: a definition that reads each lane once and asks which are active", rc == 0 and f"@air.{name}{sfx}(" not in out and reads == lanes and ("active_threads_mask()" in out or "simd_ballot.i64(i1 true)" in out), out[:300])
rc, out = run("repair", one("i16", "air.quad_shuffle_rotate_up.u.i16", ["i16", "i16"]), "unrecognized AIR intrinsic family: air.quad_shuffle_rotate_up.u.i16")
check("rotating up is rotating down by the rest of the group", rc == 0 and "and i16 %n, 3" in out and "@air.quad_shuffle_rotate_down.u.i16(i16 %a, i16 %d)" in out, out)
check("a reduction the translator has is left alone", run("repair", one("i32", "air.simd_sum.u.i32", ["i32"]), "x air.simd_prefix_ y")[0] == 3)
check("a declaration with other parameters is left alone", run("repair", one("i32", "air.quad_product.u.i32", ["i32", "i32"]), "air.quad_product.")[0] == 3)
TA = "  %r = tail call <4 x i32> @air.atomic_fetch_add_explicit_texture_2d_array.u.v4i32(ptr addrspace(1) captures(none) %t, <2 x i32> %c, i32 1, <2 x i32> {o}, <4 x i32> %v, i32 0, i32 3) #2\n"
TEX = "define void @f(ptr addrspace(1) %t, <2 x i32> %c, <4 x i32> %v) {{\n" + TA + "  ret void\n}}\ndeclare <4 x i32> @air.atomic_fetch_add_explicit_texture_2d_array.u.v4i32(ptr addrspace(1) captures(none), <2 x i32>, i32, <2 x i32>, <4 x i32>, i32, i32) local_unnamed_addr #1\n"
WHY = "air.atomic_fetch_add_explicit_texture_2d_array.u.v4i32 value must be a four-lane i32 vector"
rc, out = run("repair", TEX.format(o="zeroinitializer"), WHY)
check("a texture atomic: the zero offset goes from the call and from the declaration", rc == 0 and "%c, i32 1, <4 x i32> %v, i32 0, i32 3) #2" in out and "<2 x i32>, i32, <4 x i32>, i32, i32) local_unnamed_addr" in out, out)
check("a texture atomic with any other offset is left alone", run("repair", TEX.format(o="%c"), WHY)[0] == 3)
FA = "define float @f(ptr addrspace(1) %p, float %x) {\nentry:\n  %e = alloca float, align 4\n  store float 0.0, ptr %e, align 4\n  %r = call fast float @air.atomic.global.cmpxchg.weak.f32(ptr addrspace(1) captures(none) %p, ptr nonnull %e, float %x, i32 0, i32 0, i32 2, i1 true) #6\n  tail call void @air.atomic.global.store.f32(ptr addrspace(1) %p, float %x, i32 0, i32 2, i1 true)\n  ret float %r\n}\n"
rc, out = run("repair", FA, "unrecognized AIR intrinsic family: air.atomic.global.cmpxchg.weak.f32")
check("a compare-exchange of a float works on its bits and hands back what it found", rc == 0 and ".f32(" not in out and out.count("alloca i32") == 1 and out.index("alloca i32") < out.index("alloca float") and re.search(r"%r = bitcast i32 \S+ to float", out) and re.search(r"store float \S+, ptr %e", out), out)
check("its declarations are added once", out.count("declare i32 @air.atomic.global.cmpxchg.weak.i32(") == 1 and out.count("declare void @air.atomic.global.store.i32(") == 1, out)
for why in ("air.quad_min.f32", "air.simd_active_threads_mask.i64", "air.unpack.unorm.rgb565.v3f32", WHY, "air.atomic.global.load.f32"): check(f"known refusal: {why[:40]}", run("knows", "", why)[0] == 0)
check("the loader goes on while the next refusal is one a rule knows", re.search(r"for \(int round = 0; again && rc && round < 4 && nvmtl_air_repair_knows\(why\)", LOAD) is not None)

print(f"{len(bad)} failed"); sys.exit(1 if bad else 0)
