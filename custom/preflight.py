#!/usr/bin/env python3
"""Link installed dependencies and a staged package into a private, alternate collection."""
import argparse
import json
from pathlib import Path
import subprocess

from build import describe, system_fingerprints
from port import git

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
    local = Path(git("rev-parse", "--absolute-git-dir")) / "local"
    if not folder.is_relative_to(local) or folder == local:
        raise ValueError("build folder must be under .git/local/")
    receipt = json.loads((folder / "receipt.json").read_text())
    output = folder / "test-aux.kc"
    if output.exists():
        raise ValueError(f"{output} already exists")
    baseline = system_fingerprints()
    previous = inspect(ACTIVE)
    expected = previous.copy()
    for name in CANDIDATES:
        path = folder / f"pkgroot/Library/Extensions/{name}.kext"
        bundle = describe(path, name)
        if name != "NVRMAGDC" and bundle != receipt["binaries"][name]:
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
