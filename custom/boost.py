#!/usr/bin/env python3
"""Check or stage the reviewed upstream NVK boost policy for the RTX 5080."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess

from port import sha256, verify_version

CONFIG = Path("Library/GPUBundles/nvmtl/nvrm610.conf")
DRIVER = CONFIG.with_name("libvulkan_nouveau.dylib")
ENV = "NVRM_610_BOOST"
ASSIGNMENT = b"BOOST=apps"
# The direct NVK reader uses a cached 8192-byte buffer and strstr("BOOST=").
NVK_READ_LIMIT = 8191


def check_config(contents):
    visible = contents[:NVK_READ_LIMIT].split(b"\0", 1)[0]
    offset = visible.find(b"BOOST=")
    full_line = ASSIGNMENT + b"\n"
    if re.search(rb"^[ \t]*NVRM_610_BOOST[ \t]*=", contents, re.M):
        raise ValueError(f"{CONFIG.name}: NVRM_610_BOOST can override the native BOOST=apps line")
    if (offset < 0 or (offset and visible[offset - 1:offset] != b"\n")
            or not visible[offset:].startswith(full_line)
            or contents.count(b"BOOST=") != 1):
        raise ValueError(f"{CONFIG.name}: expected a single unshadowed BOOST=apps line within the NVK read limit")


def stage(pkgroot, plan):
    config = pkgroot / CONFIG
    driver = pkgroot / DRIVER
    if sha256(driver) != plan["nvk_sha256"] or sha256(pkgroot / "install.sh") != plan["installer_sha256"]:
        raise ValueError("the packaged NVK or installer changed; review boost support and migration")
    original = config.read_bytes()
    if sha256(config) != plan["default_config_sha256"]:
        raise ValueError("the packaged nvrm610.conf changed; review boost defaults and overrides")
    staged = original + (b"" if original.endswith(b"\n") else b"\n") + ASSIGNMENT + b"\n"
    check_config(staged)
    config.write_bytes(staged)
    return {"NVRM_610_BOOST": "apps", "file_entry": ASSIGNMENT.decode(), "nvk_sha256": plan["nvk_sha256"],
            "staged_config_sha256": sha256(config), "status": "staged; installed configuration check pending"}


def check_installed(root, plan):
    if sha256(root / DRIVER) != plan["nvk_sha256"]:
        raise ValueError("installed NVK does not match the reviewed release")
    check_config((root / CONFIG).read_bytes())
    if os.environ.get(ENV) not in (None, "apps"):
        raise ValueError("the calling environment overrides BOOST=apps")
    return {"NVRM_610_BOOST": "apps", "file_entry": ASSIGNMENT.decode(), "status": "installed file and NVK verified"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="reviewed NullMoth release to verify")
    parser.add_argument("--root", type=Path, default=Path("/"), help="system root or a staged package tree")
    args = parser.parse_args()
    try:
        _, plan, _ = verify_version(args.version)
        print(json.dumps(check_installed(args.root, plan["boost"]), indent=2))
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"STOP: boost policy: {error}\n")
