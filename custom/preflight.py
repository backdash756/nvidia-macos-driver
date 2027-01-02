#!/usr/bin/env python3
"""Link installed dependencies and a staged package into a private, alternate collection."""
import argparse
import json
import os
from pathlib import Path
import subprocess

from build import describe, regression_test_paths, system_fingerprints, verify_package
import video_chain
import stand_u
from bug001_userland import inspect_pair
from port import git, verify_version

KERNELS = Path("/System/Library/KernelCollections")
ACTIVE = Path("/Library/KernelCollections/AuxiliaryKernelExtensions.kc")
CANDIDATES = ("NVRM", "NVRMFB", "NVAccel", "NVRMAGDC", "NMXAudio")


def inspect(path):
    report = subprocess.check_output(["/usr/bin/kmutil", "inspect", "-a", "x86_64", "--show-kext-uuids",
                                      "-A", str(path)], text=True)
    records = {}
    for line in report.splitlines():
        if line.startswith("com."):
            identifier, version, path, uuid = line.split("\t")
            records[identifier] = (version, path, uuid)
    if not records:
        raise ValueError("the AuxKC report did not include any extensions")
    return records


def preflight(folder, verify_only=False):
    folder = folder.resolve()
    local = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir")) / "local"
    if not folder.is_relative_to(local) or folder == local:
        raise ValueError("build folder must be under .git/local/")
    receipt = json.loads((folder / "receipt.json").read_text())
    _, plan, patches = verify_version(receipt["release"])
    if receipt["commit"] != git("rev-parse", "HEAD"):
        raise ValueError("build receipt belongs to a different source tree")
    if receipt["patches"] != patches:
        raise ValueError("build receipt does not account for the reviewed patch set")
    if any(receipt["tests"].get(test) != "passed" for test in regression_test_paths(plan)):
        raise ValueError("build receipt is missing required regression tests")
    if "BUG-001" in patches and "bug_001" not in receipt:
        raise ValueError("build receipt is missing the reviewed BUG-001 binary pair")
    if "bug_001" in receipt:
        bundle = folder / "pkgroot/Library/GPUBundles/NVMTLDriver.bundle"
        if inspect_pair(bundle) != receipt["bug_001"]["binaries"]:
            raise ValueError("BUG-001 plugin and decoder no longer match the build receipt")
    verify_package(folder / "pkgroot")
    metal = folder / "pkgroot/Library/GPUBundles/NVMTLDriver.bundle/Contents/MacOS"
    if receipt.get("video_chain") != video_chain.inspect(metal, patches):
        raise ValueError("the final providers do not match the reviewed video chain")
    if "NM-PAGEOFF-IOVA" in patches:
        nvrm = folder / "pkgroot/Library/Extensions/NVRM.kext/Contents/MacOS/NVRM"
        sensor = folder / "efi-companion/SMCNvidiaGPU.kext"
        expected = {"sensor": stand_u.verify_sensor(sensor, nvrm),
                    "trust_cdhashes": stand_u.trust_hashes(metal.parents[1])}
        if receipt.get("stand_u") != expected:
            raise ValueError("sensor or plugin trust hashes differ from the build receipt")
    for name in CANDIDATES:
        if describe(folder / f"pkgroot/Library/Extensions/{name}.kext", name,
                    signed=name != "NVRMAGDC") != receipt["binaries"][name]:
            raise ValueError(f"{name} differs from build receipt")
    if verify_only:
        print("PASS: staged files, patches, tests, provider chain and companion")
        return
    stage = folder / "collection-input"
    output = folder / "test-aux.kc"
    if output.exists():
        raise ValueError(f"{output} already exists")
    if os.geteuid() != 0:
        raise ValueError("administrator access is needed for root-owned copies of the staging inputs")
    stage.mkdir()
    baseline = system_fingerprints()
    previous = inspect(ACTIVE)
    expected = previous.copy()
    for name in CANDIDATES:
        source = folder / f"pkgroot/Library/Extensions/{name}.kext"
        path = stage / f"{name}.kext"
        if path.exists():
            raise ValueError(f"{path} already exists")
        subprocess.run(["/usr/bin/ditto", source, path], check=True)
        subprocess.run(["/usr/sbin/chown", "-R", "root:wheel", path], check=True)
        subprocess.run(["/bin/chmod", "-R", "go-w", path], check=True)
        bundle = describe(path, name, signed=name != "NVRMAGDC")
        if bundle != receipt["binaries"][name]:
            raise ValueError(f"{name} no longer matches the build receipt")
        expected[bundle["id"]] = (bundle["version"], str(path), f'({bundle["uuid"]})')

    cmd = ["/usr/bin/kmutil", "create", "-a", "x86_64", "-k", "/System/Library/Kernels/kernel",
           "-n", "aux", "--volume-root", "/", "--allow-missing-kdk", "-x",
           "-B", str(KERNELS / "BootKernelExtensions.kc"), "-S", str(KERNELS / "SystemKernelExtensions.kc")]
    for _, path, _ in expected.values():
        cmd.extend(("--bundle-path", path))
    cmd.extend(("-A", str(output)))
    with (folder / "preflight.log").open("wb") as log:
        try:
            subprocess.run(cmd, check=True, stdout=log, stderr=subprocess.STDOUT)
        finally:
            if system_fingerprints() != baseline:
                raise ValueError("active system state changed during the preflight")
    if inspect(output) != expected:
        raise ValueError("test collection contains unexpected bundle versions, paths or UUIDs")
    (folder / "preflight.json").write_text(json.dumps({"result": "passed", "collection": output.name,
                                                       "baseline_unchanged": True}, indent=2) + "\n")
    print(output)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--verify-only", action="store_true")
    try:
        args = p.parse_args()
        preflight(args.folder, args.verify_only)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        p.exit(1, f"STOP: {error}\n")
