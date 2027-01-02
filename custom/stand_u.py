"""Private staging checks for the accepted GB203 Stand U and EFI companion."""
import json
from pathlib import Path
import re
import shutil
import subprocess

from port import ROOT, sha256

POLICY = ROOT / "custom/stand-u/identity.json"


def policy():
    return json.loads(POLICY.read_text())


def verify_sensor(sensor, nvrm):
    if sha256(nvrm) not in policy()["sensor"]["nvrm_sha256"]:
        raise ValueError("NVRM differs from both sensor bindings; rebuild and test SMCNvidiaGPU for this NVRM")
    files = {str(p.relative_to(sensor)): sha256(p) for p in sensor.rglob("*")
             if p.is_file() and not p.is_symlink()}
    if files != policy()["sensor"]["files"]:
        raise ValueError("SMCNvidiaGPU does not match the reviewed companion")
    subprocess.run(["codesign", "--verify", "--strict", sensor], check=True)
    return files


def stage_sensor(source, folder, nvrm):
    if source is None:
        raise ValueError("Stand U requires --sensor-kext pointing to the reviewed companion")
    files = verify_sensor(source, nvrm)
    destination = folder / "efi-companion/SMCNvidiaGPU.kext"
    shutil.copytree(source, destination)
    if verify_sensor(destination, nvrm) != files:
        raise ValueError("staged sensor differs from the verified input")
    return files


def trust_hashes(bundle):
    """Record x86_64 CDHashes after final signing for installer/preflight review."""
    result = {}
    metal = bundle / "Contents/MacOS"
    for path in sorted(metal.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        if path.name != "NVMTLDriver" and not path.name.endswith(".dylib"):
            continue
        info = subprocess.run(["codesign", "-dvvv", "--arch", "x86_64", path],
                              check=True, text=True, capture_output=True)
        match = re.search(r"^CDHash=([a-f0-9]{40})$", info.stderr, re.M)
        if not match:
            raise ValueError(f"{path}: missing x86_64 CDHash")
        result[str(path.relative_to(bundle))] = match[1]
    if "Contents/MacOS/NVMTLDriver" not in result or len(result) > 256:
        raise ValueError("incomplete or oversized plugin trust list")
    return result
