#!/usr/bin/env python3
"""Link installed dependencies and a staged package into a private, alternate collection."""
import argparse
import json
import os
from pathlib import Path
import subprocess

from build import describe, regression_test_paths, system_fingerprints
import hevc_submit
import nvenc_submit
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


def preflight(folder):
    folder = folder.resolve()
    local = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir")) / "local"
    if not folder.is_relative_to(local) or folder == local:
        raise ValueError("build folder must be under .git/local/")
    receipt = json.loads((folder / "receipt.json").read_text())
    _, plan, patches = verify_version(receipt["release"])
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
    if patches.get(nvenc_submit.KEY, {}).get("state") in {"applied", "adapted"}:
        metal = folder / "pkgroot/Library/GPUBundles/NVMTLDriver.bundle/Contents/MacOS"
        if receipt.get("nvenc_submit") != nvenc_submit.inspect(metal):
            raise ValueError("NVENC providers do not match the reviewed submission fix")
    if patches.get(hevc_submit.KEY, {}).get("state") in {"applied", "adapted"}:
        decoder = folder / "pkgroot/Library/GPUBundles/NVMTLDriver.bundle/Contents/MacOS" / hevc_submit.LIB
        expected = {"input": hevc_submit.SOURCE, "output": hevc_submit.OUTPUT}
        if receipt.get("hevc_submit") != expected or hevc_submit.digest(decoder.read_bytes()) != hevc_submit.OUTPUT:
            raise ValueError("HEVC decoder does not match the reviewed submission fix")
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
    try:
        preflight(p.parse_args().folder)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        p.exit(1, f"STOP: {error}\n")
