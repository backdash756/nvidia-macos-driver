#!/usr/bin/env python3
"""A refusal kept for later processes is read back only by the plug-in build that wrote it, and is stored only when it was slow."""
import pathlib, subprocess, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]; SRC = (ROOT / "plugin/NVMTLLibraryLoad.m").read_text()
body = SRC[SRC.index("static NSString *nvmtl_plugin_build(void) {"):SRC.index("NSData *nvmtl_compile_library_entry(NSData *air,")]
H = r'''
#import <Foundation/Foundation.h>
#include <dlfcn.h>
#include <mach-o/loader.h>
static NSString *nvmtl_spvcache_path(NSData *air, NSString *stage) { return [NSString stringWithFormat:@"%s/%@", getenv("T"), stage]; }
static NSData *nvmtl_cache_read(NSString *p) { return [NSData dataWithContentsOfFile:p]; }
''' + body + r'''
int main(void) { @autoreleasepool {
    NSString *p = nvmtl_refusal_path([NSData data], @"kernel"), *id = nvmtl_plugin_build(); int bad = 0;
#define OK(c, n) do { int ok = (c); bad += !ok; printf("%s %s\n", ok ? "ok  " : "FAIL", n); } while (0)
    OK(id.length == 36, "this build has an identity"); OK([p hasSuffix:@"/refused-kernel"], "a name of its own beside the shader's");
    OK(!nvmtl_refusal_read(p), "nothing noted"); 
    [[id stringByAppendingString:@"\nwhy\nit is"] writeToFile:p atomically:YES encoding:4 error:nil]; OK([nvmtl_refusal_read(p) isEqual:@"why\nit is"], "the reason comes back whole");
    [@"00000000-0000-0000-0000-000000000000\nwhy" writeToFile:p atomically:YES encoding:4 error:nil]; OK(!nvmtl_refusal_read(p), "another build's note does not count");
    [[id stringByAppendingString:@"\n"] writeToFile:p atomically:YES encoding:4 error:nil]; OK(!nvmtl_refusal_read(p), "a note without a reason does not count");
    setenv("NVMTL_NO_REFUSAL_CACHE", "1", 1); OK(!nvmtl_refusal_path([NSData data], @"kernel"), "the switch turns it off"); return bad; } }
'''
with tempfile.TemporaryDirectory() as t:
    d = pathlib.Path(t); (d / "h.m").write_text(H)
    subprocess.run(["xcrun", "clang", "-arch", "x86_64", "-fobjc-arc", "-Wall", "-Werror", "-framework", "Foundation", "-o", d / "h", d / "h.m"], check=True)
    rc = subprocess.run([d / "h"], env={"T": t}).returncode
ok = "err[0] && refusal && clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW) - asked > NVMTL_REFUSAL_WORTH_NS" in SRC
print(("ok  " if ok else "FAIL"), "only a slow refusal is stored"); sys.exit(rc + (not ok))
