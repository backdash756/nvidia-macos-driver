"""Build and validate the paired BUG-001 userland components from reviewed inputs."""
import os
from pathlib import Path
import shutil
import subprocess

from port import ROOT, sha256

PLUGIN = "NVMTLDriver"
LIBRARY = "libnvencvt.dylib"
INSTALL_NAME = "@rpath/libnvencvt.dylib"
EXPORTS = {
    "_NVDecVT_CreateInstance", "_NVDecVT_RegisterH264", "_NVEncVT_CreateInstance",
    "_NVEncVT_Register", "_NVEncVT_RegisterDecoders",
}
INPUTS = {
    "mesa.tar.gz": "585f09d6149a833d0065d89079ba016f1b301649bbaab2d372a9658e66ba7c35",
    "ogkm.tar.gz": "619d7b5ce1f79c3211afdbf87d02b2174d268b10d005c5b8f994be22299be681",
    "ogd.tar.gz": "901999de58461d953531f55445a3f653ca76ff58cec722bedb9f064d25808707",
    "CMBaseObjectSPI.h": "2e30b39dadff06145a1dfc29f735b9067eb99d08151a7fe8b9464803df784a62",
    "VTVideoDecoderSPI.h": "3d3f58450ba71ec689a50dfab37d3d84e3d7e686c20b01d5892300866030092f",
}


def command(*args, **kwargs):
    return subprocess.run([str(arg) for arg in args], check=True, **kwargs)


def output(*args):
    return command(*args, capture_output=True, text=True).stdout


def compile_component(name, cwd, log, *args):
    env = {key: value for key, value in os.environ.items()
           if key not in {"CPATH", "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH", "OBJC_INCLUDE_PATH", "LIBRARY_PATH"}}
    with log.open("wb") as stream:
        try:
            command("xcrun", "clang", "-arch", "x86_64", "-mmacosx-version-min=15.0",
                    "-Werror=unguarded-availability-new", *args, cwd=cwd,
                    stdout=stream, stderr=subprocess.STDOUT, env=env)
        except subprocess.CalledProcessError:
            raise ValueError(f"{name} compilation failed; see {log}") from None
    warnings = sum(": warning:" in line for line in log.read_text().splitlines())
    command("bash", ROOT / "build/warn_ceiling.sh", name, warnings, log)


def inspect_pair(bundle):
    metal = bundle / "Contents/MacOS"
    result = {}
    for name in (PLUGIN, LIBRARY):
        binary = metal / name
        if output("lipo", "-archs", binary).strip() != "x86_64":
            raise ValueError(f"{name}: expected x86_64")
        floor = [line.split()[1] for line in output("vtool", "-show-build", binary).splitlines()
                 if line.split() and line.split()[0] == "minos"]
        if floor != ["15.0"]:
            raise ValueError(f"{name}: expected macOS 15.0 deployment target")
        parts = output("dwarfdump", "--uuid", binary).split()
        if len(parts) < 3 or parts[0] != "UUID:" or parts[2] != "(x86_64)":
            raise ValueError(f"{name}: missing x86_64 UUID")
        result[name] = {"uuid": parts[1], "sha256": sha256(binary), "minos": floor[0]}
    strings = set(output("strings", "-a", metal / PLUGIN).splitlines())
    if not {"NVMTL_FLAVOR=release", "NVDecVT_RegisterH264"} <= strings or "NVMTL_FLAVOR=dev" in strings:
        raise ValueError("the release plugin does not look up the H.264-only entry point")
    if any(token in strings for token in ("nvmtl-dump-request", "nvmtl-trace-request", "nvmtl-noseed", "nvmtl-passtime-request")):
        raise ValueError("the release plugin contains a development request name")
    exports = {line.split()[-1] for line in output("nm", "-gU", metal / LIBRARY).splitlines() if line}
    if exports != EXPORTS or output("otool", "-D", metal / LIBRARY).splitlines()[-1] != INSTALL_NAME:
        raise ValueError("unexpected NVENCVT export set or install name")
    command("codesign", "--verify", "--strict", metal / LIBRARY)
    command("codesign", "--verify", "--deep", "--strict", bundle)
    result[LIBRARY].update(install_name=INSTALL_NAME, exports=sorted(exports))
    return result


def build_pair(inputs, work, bundle, version):
    for name, digest in INPUTS.items():
        if sha256(inputs / name) != digest:
            raise ValueError(f"BUG-001 input {name} differs from its reviewed SHA-256")
    work.mkdir()
    mesa, ogkm, ogd = (work / name for name in ("mesa", "ogkm", "ogd"))
    for dest in (mesa, ogkm, ogd):
        dest.mkdir()
        archive = inputs / f"{dest.name}.tar.gz"
        args = ["tar", "-xzf", archive, "-C", dest, "--strip-components=1"]
        if dest == mesa:
            args.append("mesa-mirror-90a959ebba9dbb36f2ea5176091c15d6ebdd0af0/include")
        command(*args)
    nvenc = ROOT / "vendor/nvenc"
    plugin = work / PLUGIN
    library = work / LIBRARY
    compile_component("plugin", ROOT / "plugin", work / "plugin.log",
                      "-bundle", "-fobjc-arc", "-O1", "-DNVMTL_RELEASE=1", "-Wno-protocol",
                      "-Wno-incomplete-implementation", "-I", mesa / "include", "-o", plugin,
                      "NVMTLDevice.m", "nvmtl_dlss.c", "dlss/elfhost.c", "dlss/lnxlibc.c",
                      "-framework", "Foundation", "-framework", "Metal", "-framework", "IOSurface",
                      "-framework", "IOKit", "-framework", "CoreFoundation", "-framework", "MetalFX", "-liconv")
    compile_component("nvencvt", nvenc, work / "nvencvt.log",
                      "-O2", "-Wall", "-fvisibility=hidden", "-dynamiclib", f'-DNVENC_VERSION="{version}-bug-001"',
                      "-install_name", INSTALL_NAME, "-o", library, "vt/nvencvt.c", "vt/nvencvt_dec.c",
                      *sorted(str(path.relative_to(nvenc)) for path in (nvenc / "src").glob("*.c")),
                      "-I", "src", "-I", inputs, "-I", ogkm / "src/common/sdk/nvidia/inc",
                      "-I", ogkm / "src/nvidia/arch/nvalloc/unix/include", "-I", ogd / "classes/video",
                      "-framework", "IOKit", "-framework", "CoreFoundation", "-framework", "CoreMedia",
                      "-framework", "CoreVideo", "-framework", "VideoToolbox", "-framework", "Accelerate",
                      "-framework", "IOSurface")
    metal = bundle / "Contents/MacOS"
    shutil.copy2(plugin, metal / PLUGIN)
    shutil.copy2(library, metal / LIBRARY)
    command("codesign", "--force", "--sign", "-", metal / LIBRARY)
    command("codesign", "--force", "--sign", "-", bundle)
    return {"inputs": INPUTS, "binaries": inspect_pair(bundle)}
