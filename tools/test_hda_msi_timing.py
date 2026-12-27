#!/usr/bin/env python3
"""Check MSI repair ordering, native PM observers, and snapshot lifetime."""
from pathlib import Path

source = (Path(__file__).resolve().parents[1] / "kexts/NVRM/NVRM.cpp").read_text()
start = source.index("void NVRM::gpuResume()")
resume = source[start:source.index("\n}\n", start)]
assert (resume.index("pciRestoreAfterWake() && gpuAnswers()")
        < resume.index("if (ok) repairHdaMsi(\"early\");")
        < resume.index("rm_power_management(NULL, &fNv, NV_PM_ACTION_RESUME)")
        < resume.index("nv_xnu_pm_open()")
        < resume.index("if (ok) repairHdaMsi(\"late\");")
        < resume.index("notifyFramebuffers("))
start = source.index("void NVRM::repairHdaMsiLocked(const char *phase)")
repair = source[start:source.index("\n}\n", start)]
assert "fHdaMsiSaved = {};" not in repair
assert repair.count("nvrmMsiRepairAllowed(") == 2  # initial and immediate pre-write checks
assert repair.index("nvrmMsiRepairAllowed(saved, now") < repair.index("hda->configWrite32(msi + 16")
assert repair.count("nvrmReadHdaMsi(hda, false)") == 2
assert "configWrite16(kIOPCIConfigCommand" not in repair and "configWrite16(0x04" not in repair
assert "nvrmReadHdaMsi(hda, true)" in source
def body(signature):
    start = source.index(signature)
    return source[start:source.index("\n}\n", start)]

remap = body("void NVRM::repairHdaMsiRemappedLocked(")
assert "repairHdaMsiRemappedLocked(phase, hda, current)" in repair
assert "nv_requires_dma_remap(&fNv)" in remap
assert remap.count("nvrmMsiRemapRepairAllowed(") == 2
assert remap.index("nvrmMsiRemapRepairAllowed(saved, now") < remap.index("hda->configWrite32(msi + 16")
assert remap.index("nvrmMsiSameAssignment(before, maskedAssignment)") < remap.index("hda->configWrite32(msi + 4")
assert "nvrmMsiRemapAddress(confirmed.index)" in remap
assert "configWrite16" not in remap
assert "nvrmMsiRemapBaseline(route, assignment)" in body("void NVRM::saveHdaMsi(")
assert "fHdaMsiAssignment = {};" in body("void NVRM::finishHdaMsiWake()")

callback = body("IOReturn NVRM::powerStateDidChangeTo(")
assert callback.index("IOLockLock(fHdaMsiLock)") < callback.index("if (fHdaMsiWakeArmed)")
assert 'if (device == fHdaPciInterest) repairHdaMsiLocked("pci-post-power")' in callback
assert 'if (device == fHdaControllerInterest) repairHdaMsiLocked("controller-post-power")' in callback
assert "ordinal != 2" in callback and "return kIOPMAckImplied;" in callback
assert "registerInterestedDriver(this)" in body("void NVRM::registerHdaMsiInterest()")
stop = body("void NVRM::stopHdaMsiInterest()")
assert stop.count("deRegisterInterestedDriver(this)") == 2
assert stop.index("IOLockUnlock(fHdaMsiLock)") < stop.index("deRegisterInterestedDriver(this)")
assert "stopHdaMsiInterest();" in body("void NVRM::stop(IOService *provider)")
suspend = body("void NVRM::gpuSuspend()")
assert suspend.index('saveHdaMsi("standby")') < suspend.index("fHdaMsiWakeArmed = true")
complete = body("void NVRM::finishHdaMsiWake()")
assert complete.index("fHdaMsiWakeArmed = false") < complete.index("fHdaMsiSaved = {}")
fb = (Path(__file__).resolve().parents[1] / "kexts/NVRMFB/fb/nvrm-fb.cpp").read_text()
assert "case kIOMessageSystemHasPoweredOn:\n        me->snapshotHdaMsi(false, true);" in fb
print("PASS: early and late GPU checks, audio PCI/controller PM checkpoints, serialized restore, root-completion lifetime")
