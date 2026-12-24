#!/usr/bin/env python3
"""Check that the HDA MSI repair precedes RM resume, with a guarded late recheck."""
from pathlib import Path

source = (Path(__file__).resolve().parents[1] / "kexts/NVRM/NVRM.cpp").read_text()
start = source.index("void NVRM::gpuResume()")
resume = source[start:source.index("\n}\n", start)]
assert (resume.index("pciRestoreAfterWake() && gpuAnswers()")
        < resume.index("if (ok) repairHdaMsi(false);")
        < resume.index("rm_power_management(NULL, &fNv, NV_PM_ACTION_RESUME)")
        < resume.index("nv_xnu_pm_open()")
        < resume.index("if (ok) repairHdaMsi(true);")
        < resume.index("notifyFramebuffers("))
start = source.index("void NVRM::repairHdaMsi(bool finalAttempt)")
repair = source[start:source.index("\n}\n", start)]
assert repair.count("fHdaMsiSaved = {};") == 1
assert "if (finalAttempt) fHdaMsiSaved = {};" in repair
assert repair.count("nvrmMsiRepairAllowed(") == 2  # initial and immediate pre-write checks
assert repair.index("nvrmMsiRepairAllowed(saved, now") < repair.index("hda->configWrite32(msi + 16")
assert repair.count("nvrmReadHdaMsi(hda, false)") == 2
assert "configWrite16(kIOPCIConfigCommand" not in repair and "configWrite16(0x04" not in repair
assert "nvrmReadHdaMsi(hda, true)" in source
print("PASS: early repair after PCI restore, late recheck before FB notification, snapshot retained until final check")
