#!/usr/bin/env python3
"""Rebuild NullMoth kexts and assemble a private payload from an official release."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile

import boost
import bug001_userland
import video_chain
import stand_u
from nmx_audio import adjust
from port import ROOT, git, sha256, verify_version


def run(*args, **kwargs):
    return subprocess.run([str(arg) for arg in args], check=True, **({"cwd": ROOT} | kwargs))


def output(*args):
    return run(*args, capture_output=True, text=True).stdout.strip()


def logged(log, *args, **kwargs):
    try:
        with log.open("wb") as stream:
            run(*args, stdout=stream, stderr=subprocess.STDOUT, **kwargs)
    except subprocess.CalledProcessError as error:
        raise ValueError(f"failed: {log}") from error


def macho_payload(path):
    """Fingerprint a thin x86_64 Mach-O without its code signature."""
    data = bytearray(path.read_bytes())
    if data[:4] != b"\xcf\xfa\xed\xfe":
        raise ValueError(f"expected a thin 64-bit Mach-O: {path}")
    offset = 32
    for _ in range(struct.unpack_from("<I", data, 16)[0]):
        command, size = struct.unpack_from("<2I", data, offset)
        # Re-signing also changes __LINKEDIT segment sizes. Its content before
        # the signature and its file/virtual addresses remain in the fingerprint.
        if command == 0x19 and data[offset + 8:offset + 24].rstrip(b"\0") == b"__LINKEDIT":
            struct.pack_into("<Q", data, offset + 32, 0)  # vmsize
            struct.pack_into("<Q", data, offset + 48, 0)  # filesize
        if command == 0x1D:
            start, length = struct.unpack_from("<2I", data, offset + 8)
            if start + length != len(data):
                raise ValueError(f"unexpected Mach-O signature extent: {path}")
            return hashlib.sha256(data[:offset] + data[offset + size:start]).hexdigest()
        offset += size
    raise ValueError(f"missing Mach-O signature: {path}")


def describe(bundle, executable, signed=True):
    binary = bundle / "Contents/MacOS" / executable
    plist = bundle / "Contents/Info.plist"
    value = plistlib.loads(plist.read_bytes())
    match = re.search(r"UUID: ([0-9A-F-]+) \(x86_64\)", output("dwarfdump", "--uuid", binary))
    if not match:
        raise ValueError(f"missing x86_64 UUID: {binary}")
    run("plutil", "-lint", plist)
    if signed:
        run("codesign", "--verify", "--strict", bundle)
    return {"uuid": match[1], "version": value["CFBundleVersion"], "id": value["CFBundleIdentifier"],
            "sha256": sha256(binary), "payload_sha256": macho_payload(binary) if signed else sha256(binary), "plist_sha256": sha256(plist)}


def system_fingerprints():
    extensions = Path("/Library/Extensions")
    collection = Path("/Library/KernelCollections/AuxiliaryKernelExtensions.kc")
    names = ("NVRM", "NVRMFB", "NVAccel", "NMXAudio", "NVRMAGDC", "NMHDA", "AppleALCU")
    found = {}
    for name in names:
        bundle = extensions / f"{name}.kext"
        found[name] = {str(p.relative_to(bundle)): sha256(p) for p in bundle.rglob("*") if p.is_file()}
    if collection.is_file():
        found["auxkc"] = sha256(collection)
    config = Path("/") / boost.CONFIG
    found["boost_config"] = sha256(config) if config.is_file() else None
    args = subprocess.run(["/usr/sbin/nvram", "-x", "boot-args"], capture_output=True, check=False)
    found["boot_args"] = {"status": args.returncode, "sha256": hashlib.sha256(args.stdout).hexdigest()}
    return found


def verify_package(pkgroot):
    run("shasum", "-a", "256", "--strict", "-c", "SHA256SUMS", "--quiet", cwd=pkgroot)
    run("bash", pkgroot / "sums_complete.sh", pkgroot)


def finalize_package(pkgroot, version, binaries):
    libs = pkgroot / "Library"
    adgc = libs / "Extensions/NVRMAGDC.kext"
    binaries["NVRMAGDC"] = describe(adgc, "NVRMAGDC", signed=False)
    # The installer selects the OS-specific copy and keeps it for later boots.
    active = libs / "Extensions/NVAccel.kext"
    tahoe = libs / "NullMoth/kexts/26/NVAccel.kext"
    if plistlib.loads((active / "Contents/Info.plist").read_bytes()) != plistlib.loads((tahoe / "Contents/Info.plist").read_bytes()):
        raise ValueError("the packaged Tahoe NVAccel plist differs from the release metadata")
    shutil.rmtree(tahoe)
    shutil.copytree(active, tahoe)
    if describe(tahoe, "NVAccel") != binaries["NVAccel"]:
        raise ValueError("the archived Tahoe NVAccel variant does not match the candidate")

    baseline = pkgroot / "BASELINE-IDENTITY.json"
    baseline.rename(pkgroot / "UPSTREAM-BASELINE-IDENTITY.json")
    identity = {
        "package_version": version, "scope": "RTX 5080 custom build for Tahoe",
        "qualification": "local build and regression tests; hardware validation pending",
        "paired_kexts": {name: {"sha256": item["sha256"], "uuid": item["uuid"]}
                         for name, item in binaries.items()},
    }
    baseline.write_text(json.dumps(identity, indent=2) + "\n")
    checksums = pkgroot / "SHA256SUMS"
    files = sorted(path for path in pkgroot.rglob("*") if path.is_file() and not path.is_symlink() and path != checksums)
    checksums.write_text("".join(f"{sha256(path)}  {path.relative_to(pkgroot)}\n" for path in files))
    verify_package(pkgroot)


def install_built_kext(built, target, name, iommu=False):
    original = plistlib.loads((target / "Contents/Info.plist").read_bytes())
    reviewed = plistlib.loads((built / "Contents/Info.plist").read_bytes())
    if iommu and name == "NVRM":
        original["IOKitPersonalities"]["NVRM"]["IOPCIUseDeviceMapper"] = True
    for key in ("CFBundleIdentifier", "OSBundleLibraries", "IOKitPersonalities"):
        if original.get(key) != reviewed.get(key):
            raise ValueError(f"{name}: release and built bundle disagree on {key}")
    if iommu and name == "NVRM":
        (target / "Contents/Info.plist").write_bytes(plistlib.dumps(original))
    shutil.copy2(built / f"Contents/MacOS/{name}", target / f"Contents/MacOS/{name}")
    run("codesign", "--force", "--sign", "-", "--timestamp=none", target)
    return describe(target, name)


def regression_test_paths(plan):
    return list(dict.fromkeys(plan["tests"] +
                            [test for decision in plan["patches"].values() for test in decision.get("tests", [])] +
                            ["tools/test_boost_apps.py", "tools/test_install_keeps_my_settings.py", "custom/test_boost.py",
                             "custom/test_port_policy.py"]))


def run_regression_tests(plan, log_dir, bug001_inputs=None):
    results = {}
    for test in regression_test_paths(plan):
        source = ROOT / test
        log = log_dir / (Path(test).stem + ".log")
        if source.suffix == ".py":
            if test.startswith("custom/stand-u/tests/"):
                args = [ROOT]
                if source.name == "test_geh.py":
                    args.append(ROOT / "custom/stand-u/compare-a2d")
                logged(log, sys.executable, "-B", source, *args)
            elif source.name == "test_nvenc_parsers.py" and bug001_inputs:
                with tempfile.TemporaryDirectory() as folder:
                    if sha256(bug001_inputs / "ogd.tar.gz") != bug001_userland.INPUTS["ogd.tar.gz"]:
                        raise ValueError("unreviewed NVDEC parser headers")
                    run("tar", "-xzf", bug001_inputs / "ogd.tar.gz", "-C", folder, "--strip-components=1")
                    logged(log, sys.executable, "-B", source,
                           env=os.environ | {"NVDEC_HEADERS": str(Path(folder) / "classes/video")})
            else:
                logged(log, sys.executable, "-B", source)
        elif source.suffix in {".cpp", ".c"}:
            with tempfile.TemporaryDirectory() as folder:
                executable = Path(folder) / "test"
                compiler, standard = ("clang++", "-std=c++17") if source.suffix == ".cpp" else ("clang", "-std=c11")
                logged(log.with_suffix(".compile.log"), compiler, standard, "-Wall", "-Wextra", "-I", ROOT / "kexts/NVRM", "-I", ROOT / "kexts/NVRM/accel", source, "-o", executable)
                logged(log, executable)
        else:
            raise ValueError(f"unsupported regression test: {test}")
        results[test] = "passed"
    return results


def prepare(args):
    _, plan, patches = verify_version(args.version)
    bug001 = patches.get("BUG-001")
    rebuild_userland = bug001 and bug001["state"] in {"applied", "adapted"}
    if bool(args.bug001_inputs) != bool(rebuild_userland):
        raise ValueError("BUG-001 local dispositions require --bug001-inputs; upstream builds use the release pair")
    build_path = args.out.resolve()
    # An untracked, private path also prevents accidental git add of release binaries.
    if not build_path.is_relative_to(Path(git("rev-parse", "--path-format=absolute", "--git-common-dir")) / "local"):
        raise ValueError("build output must be under .git/local/")
    if build_path.exists():
        raise ValueError(f"output already exists: {build_path}")
    if sha256(args.release) != plan["asset_sha256"]:
        raise ValueError("the official release archive checksum does not match the reviewed plan")
    baseline = system_fingerprints() if args.compare_installed else None
    env = {k: v for k, v in os.environ.items()
           if k not in {"KMS_ARCHIVE", "NVRM_PRISTINE_OGKM", "RE", "MINVER", "FB_DEFS", "NM_TAHOE", "NV_VERSION"}}
    env["NV_VERSION"] = plan["nvidia_version"]
    build_path.mkdir(parents=True)
    run("tar", "-xzf", args.release, "-C", build_path)
    pkgroot = build_path / "pkgroot"
    verify_package(pkgroot)
    boost_receipt = boost.stage(pkgroot, plan["boost"])
    ogkm = args.ogkm
    if args.nvidia_source:
        if sha256(args.nvidia_source) != plan["nvidia_asset_sha256"]:
            raise ValueError("the official NVIDIA source archive checksum does not match")
        pristine = build_path / "pristine"
        vendor = build_path / "vendor"
        pristine.mkdir()
        vendor.mkdir()
        run("tar", "-xzf", args.nvidia_source, "-C", pristine, "--strip-components=1")
        logged(build_path / "vendor-patches.log", "bash", "tools/test_patch_chain.sh", pristine)
        logged(build_path / "rm.log", "bash", "build/build_rm620.sh", vendor, pristine, env=env)
        logged(build_path / "kms.log", "bash", "build/build_kms620.sh", vendor, env=env)
        ogkm = vendor / f'ogkm-{plan["nvidia_version"]}'
    archives = {
        "RM": sha256(ogkm / "src/nvidia/_out/Darwin_x86_64/libnvkernel.a"),
        "NVKMS": sha256(ogkm / "src/nvidia-modeset/_out/Darwin_x86_64/libnvkms.a"),
    }
    if args.ogkm and archives != plan["reference_archives"]:
        raise ValueError("prebuilt NVIDIA archives do not match the reviewed reference; use --nvidia-source")

    tests = run_regression_tests(plan, build_path, args.bug001_inputs)

    env.update(OGKM=str(ogkm), NM_TAHOE="1")
    src = ROOT / "kexts"
    commands = {
        "NVRM": ("build/build_nvrm.sh", src / "NVRM", ogkm),
        "NVRMFB": ("build/fb_build.sh", src),
        "NVAccel": ("build/accel_build.sh", src / "NVRM"),
    }
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = [pool.submit(logged, build_path / f"{name}.log", "bash", *cmd, build_path / name, env=env)
                for name, cmd in commands.items()]
        for job in jobs:
            job.result()

    libs = pkgroot / "Library"
    binaries = {}
    audio = libs / "Extensions/NMXAudio.kext"
    upstream_audio = describe(audio, "NMXAudio")
    audio_decision = patches["NM-AUDIO-PLIST"]["state"]
    if audio_decision != "upstream":
        adjust(audio / "Contents/Info.plist")
        run("codesign", "--force", "--sign", "-", audio)
    binaries["NMXAudio"] = describe(audio, "NMXAudio")
    if binaries["NMXAudio"]["payload_sha256"] != upstream_audio["payload_sha256"]:
        raise ValueError("NMXAudio changed outside its signature")
    for name in commands:
        built = build_path / name / f"{name}.kext"
        target = libs / f"Extensions/{name}.kext"
        binaries[name] = install_built_kext(built, target, name, iommu="NM-IOMMU-DMA" in patches)
    companions = {}
    if "NM-IOMMU-DMA" in patches:
        legacy_env = dict(env)
        legacy_env.pop("NM_TAHOE", None)
        logged(build_path / "NVAccel-15.log", "bash", "build/accel_build.sh", src / "NVRM", build_path / "NVAccel-15", env=legacy_env)
        companions["NVAccel-15"] = install_built_kext(build_path / "NVAccel-15/NVAccel.kext", libs / "NullMoth/kexts/15/NVAccel.kext", "NVAccel")
        logged(build_path / "NMIntelFB.log", "bash", src / "NMIntelFB/build.sh", build_path / "NMIntelFB", env=env)
        companions["NMIntelFB"] = install_built_kext(build_path / "NMIntelFB/NMIntelFB.kext", libs / "NullMoth/kexts/NMIntelFB.kext", "NMIntelFB")
        companions["NMIntelFBVirtual"] = describe(build_path / "NMIntelFB/NMIntelFBVirtual.kext", "NMIntelFBVirtual", signed=False)
    metal = libs / "GPUBundles/NVMTLDriver.bundle/Contents/MacOS"
    video_receipt = video_chain.apply(metal, patches)
    if video_receipt["steps"] and not rebuild_userland:
        run("codesign", "--force", "--sign", "-", metal.parents[1])
        run("codesign", "--verify", "--deep", "--strict", metal.parents[1])
    bug001_receipt = None
    if rebuild_userland:
        bug001_receipt = bug001_userland.build_pair(
            args.bug001_inputs, build_path / "bug-001-userland", metal.parents[1], args.version)
    elif bug001:
        bug001_receipt = {"binaries": bug001_userland.inspect_pair(metal.parents[1])}
    encoder_id = output("otool", "-D", metal / "libnvencvt.dylib").splitlines()[-1]
    if plan.get("encoder_id") and encoder_id != plan["encoder_id"]:
        raise ValueError(f"unexpected released encoder install name: {encoder_id}")
    stand_u_receipt = None
    if "NM-PAGEOFF-IOVA" in patches:
        stand_u_receipt = {
            "sensor": stand_u.stage_sensor(args.sensor_kext, build_path,
                                           libs / "Extensions/NVRM.kext/Contents/MacOS/NVRM"),
            "trust_cdhashes": stand_u.trust_hashes(metal.parents[1]),
        }
    finalize_package(pkgroot, args.version, binaries)
    comparison = {}
    if baseline is not None:
        for name, data in binaries.items():
            reference = Path("/Library/Extensions") / f"{name}.kext"
            installed_binary = reference / "Contents/MacOS" / name
            installed_payload = sha256(installed_binary) if name == "NVRMAGDC" else macho_payload(installed_binary)
            same_payload = installed_payload == data["payload_sha256"]
            same_plist = (plistlib.loads((reference / "Contents/Info.plist").read_bytes()) ==
                          plistlib.loads((libs / f"Extensions/{name}.kext/Contents/Info.plist").read_bytes()))
            comparison[name] = {"same_code_as_installed": same_payload, "same_parsed_plist": same_plist}
        if system_fingerprints() != baseline:
            raise ValueError("the active baseline changed during preparation")
    receipt = {"release": args.version, "official_commit": plan["tag"], "commit": git("rev-parse", "HEAD"),
               "asset_sha256": plan["asset_sha256"], "patches": patches, "tests": tests,
               "runtime_settings": {"boost": boost_receipt},
               "sdk": output("xcrun", "--show-sdk-version"), "compiler": output("xcrun", "clang", "--version"),
               "macos_build": output("sw_vers", "-buildVersion"), "nvidia_archives": archives, "binaries": binaries,
               "metal_plugin_sha256": sha256(metal / "NVMTLDriver"), "encoder_sha256": sha256(metal / "libnvencvt.dylib"),
               "encoder_id": encoder_id if plan.get("encoder_id") or bug001 else None, "installed_comparison": comparison,
               "status": "staged / hardware and installation approval pending",
               "historical_hardware_acceptance": plan.get("hardware_acceptance"),
               "iommu_hardware_acceptance": plan.get("iommu_hardware_acceptance"), "companion_kexts": companions}
    receipt["video_chain"] = video_receipt
    if stand_u_receipt:
        receipt["stand_u"] = stand_u_receipt
    if bug001:
        receipt["bug_001"] = bug001_receipt
        receipt["status"] = "staged / this build needs installation approval and playback acceptance"
    if args.compare_installed:
        # Keep platform fingerprints private. No firmware or system state is written.
        (build_path / "system-baseline.json").write_text(json.dumps(baseline, indent=2) + "\n")
    (build_path / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(build_path / "receipt.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    parser.add_argument("--release", type=lambda p: Path(p).resolve(), required=True)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--ogkm", type=lambda p: Path(p).resolve())
    inputs.add_argument("--nvidia-source", type=lambda p: Path(p).resolve())
    parser.add_argument("--bug001-inputs", type=lambda p: Path(p).resolve())
    parser.add_argument("--sensor-kext", type=lambda p: Path(p).resolve())
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--compare-installed", action="store_true")
    try:
        prepare(parser.parse_args())
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"STOP: {error}\n")
