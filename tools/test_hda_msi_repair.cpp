#include <cassert>
#include "../kexts/NVRM/nvrm_hda_msi_policy.h"

int main()
{
    const NvrmHdaMsiRoute saved = {0x22e910de, 0x68, 0x381, 0xfee00000, 0, 0x4086, 0, true};
    NvrmHdaMsiRoute current = saved;
    current.address = 0xfee60000;
    assert(nvrmMsiDestination(saved) == 0 && nvrmMsiDestination(current) == 96);
    assert(nvrmMsiRepairAllowed(saved, current, true, false));
    assert(!nvrmMsiRepairAllowed(saved, current, true, true));
    assert(!nvrmMsiRepairAllowed(saved, current, false, false));
    auto quiet = saved;
    quiet.control &= ~1u;
    assert(nvrmMsiRepairAllowed(quiet, current, true, false));
    auto changed = current;
    changed.control &= ~1u;
    assert(!nvrmMsiRepairAllowed(saved, changed, true, false));
    changed = current; changed.control |= 0x10;
    assert(!nvrmMsiRepairAllowed(saved, changed, true, false));
    changed = current; changed.address |= 4;
    assert(!nvrmMsiRepairAllowed(saved, changed, true, false));
    changed = current; changed.address |= 0x10;
    assert(!nvrmMsiRepairAllowed(saved, changed, true, false));
    changed = current; changed.high = 1;
    assert(!nvrmMsiRepairAllowed(saved, changed, true, false));
    changed = current; changed.data++;
    assert(!nvrmMsiRepairAllowed(saved, changed, true, false));
    changed = current; changed.mask = 1;
    assert(!nvrmMsiRepairAllowed(saved, changed, true, false));
    changed = current; changed.identity++;
    assert(!nvrmMsiRepairAllowed(saved, changed, true, false));
    changed = current; changed.capability += 4;
    assert(!nvrmMsiRepairAllowed(saved, changed, true, false));
    changed = current; changed.valid = false;
    assert(!nvrmMsiRepairAllowed(saved, changed, true, false));
}
