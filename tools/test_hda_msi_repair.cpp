#include <cassert>
#include "../kexts/NVRM/nvrm_hda_msi_policy.h"

int main()
{
    // Four-head wake arrived in D0 with memory decode but BME disabled.
    assert(nvrmMsiConfigReadable(0x0402, 0x0008, false));
    assert(!nvrmMsiConfigReadable(0x0402, 0x0008, true));
    assert(nvrmMsiConfigReadable(0x0406, 0x0008, true));
    assert(nvrmMsiConfigReadable(0x0406, 0x0008, false));
    assert(!nvrmMsiConfigReadable(0x0404, 0x0008, false));
    assert(!nvrmMsiConfigReadable(0x0402, 0x000b, false));
    assert(!nvrmMsiConfigReadable(0xffff, 0x0008, false));
    assert(!nvrmMsiConfigReadable(0x0402, 0xffff, false));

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

    // Z690 firmware exposes 64 entries but only 32 registered LAPICs.
    const unsigned ids[] = {0,1,8,9,16,17,24,25,32,33,40,41,48,49,56,57,
                            64,66,68,70,72,74,76,78,80,82,84,86,88,90,92,94};
    NvrmMsiCpuTable table;
    for (unsigned n = 0; n < 32; ++n) assert(table.add(true, ids[n], true, n));
    for (unsigned n = 32; n < 64; ++n) assert(table.add(false, 0, false, 0));
    assert(table.count == 32 && table.placeholders == 32);
    assert(table.complete(32) && !table.complete(64) && !table.complete(31));
    assert(table.contains(0) && table.contains(94) && !table.contains(96));
    assert(nvrmMsiRepairAllowed(saved, current, table.contains(0), table.contains(96)));
    assert(!table.add(true, 96, false, 0));  // partial registration
    assert(!table.add(false, 0, true, 32));
    assert(!table.add(true, 0, true, 32));  // repeated APIC
    assert(!table.add(true, 96, true, 0));  // repeated processor number
    assert(!table.add(true, 256, true, 32));
    NvrmMsiCpuTable gap;
    assert(gap.add(true, 0, true, 0) && gap.add(true, 1, true, 2));
    assert(!gap.complete(2));
}
