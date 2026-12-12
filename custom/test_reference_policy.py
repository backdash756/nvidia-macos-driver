#!/usr/bin/env python3
"""Check the known patches and the static invariants used during release promotion."""
from pathlib import Path
import plistlib
import tempfile

from nmx_audio import TARGET_MATCH, adjust
from port import ROOT, git

accel = (ROOT / "kexts/NVRM/accel/nvrm-accel.cpp").read_text()
fb = (ROOT / "kexts/NVRMFB/fb/nvrm-fb.cpp").read_text()
shim = (ROOT / "kexts/NVRM/os-nvkms-xnu.cpp").read_text()
assert "nvkms_enable_overlay_layers" in shim and "0x2c02" in shim
for name in ("gNMHomeAfterCopy", "gNMHomeSourceReady", "gNMSkipContendedCopy"):
    assert f"static int {name} = 1;" in accel
assert "static int gNMRequireDirectFence;" in accel
assert "gIopFlipCache[16]" in accel
assert accel.count("i < sizeof(gIopFlipCache) / sizeof(gIopFlipCache[0])") == 2
assert "nvAccelSurfCopyReady(s, head, trace.sequence, !requireCurrent)" in accel
assert 'if (switchingHome) __asm__ __volatile__("sfence" ::: "memory");' in accel
assert "static int gFlipLatch = 1;" in fb and "static int gFlipLatchAuto = 1;" in fb
assert "if (++active == 3)" in fb
assert "fFlipCache[i].epoch == epoch && fFlipCache[i].cookie == cookie" in fb
assert "priorFlipState()" in fb[fb.index("bool NVRMNVDAFramebuffer::flipToMemory"):]
assert all(f"copied->{member} !=" in fb for member in ("handle", "phys", "kva", "width", "height", "pitch"))
assert "620-yuv420-hw.patch" in git("ls-tree", "-r", "--name-only", "HEAD", "kexts/NVRM/patches")

base = {
    "CFBundleIdentifier": "com.nullmoth.NMXAudio",
    "IOKitPersonalities": {
        "HDAudio": {"IOPCIClassMatch": "0x04030000&0xffff0000", "Other": 14},
        "HDAudioNVIDIA": {"IOPCIMatch": "0x000010de&0x0000ffff"},
    },
}
with tempfile.TemporaryDirectory() as folder:
    plist = Path(folder) / "Info.plist"
    plist.write_bytes(plistlib.dumps(base))
    adjust(plist)
    assert plistlib.loads(plist.read_bytes())["IOKitPersonalities"] == {
        "HDAudio": base["IOKitPersonalities"]["HDAudio"] | {"IOPCIPrimaryMatch": TARGET_MATCH}
    }
    try:
        adjust(plist)
    except ValueError:
        pass
    else:
        raise AssertionError("an unreviewed upstream layout was silently accepted")
print("PASS: RTX 5080, HOME, startup values, mapping cache, latch and audio policy")
