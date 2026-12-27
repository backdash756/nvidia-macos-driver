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

    // Two hardware captures: the AppleVTD address contains an interrupt
    // table index. Both wake values are outside its 512-entry table.
    NvrmHdaMsiAssignment native = {112, 400, 124, 11, 22, true};
    auto remapped = saved;
    remapped.data = 0;
    remapped.address = 0xfee00f98;
    auto broken = remapped;
    broken.address = 0xfee60e98;
    assert(nvrmMsiRemapIndex(remapped.address) == 124);
    assert(nvrmMsiRemapIndex(broken.address) == 0x3074);
    assert(nvrmMsiRemapAddress(native.index) == remapped.address);
    assert(nvrmMsiRemapBaseline(remapped, native));
    assert(nvrmMsiRemapRepairAllowed(remapped, broken, native, native));
    assert(!nvrmMsiDirect(remapped) && !nvrmMsiDirect(broken));
    assert(!nvrmMsiRemapRepairAllowed(remapped, remapped, native, native));
    assert(!nvrmMsiRemapRepairAllowed(remapped, current, native, native));
    assert(!nvrmMsiRemapRepairAllowed(saved, broken, native, native));
    auto reassigned = native;
    reassigned.index = 116;
    assert(!nvrmMsiRemapRepairAllowed(remapped, broken, native, reassigned));
    auto different = native; different.device++;
    assert(!nvrmMsiRemapRepairAllowed(remapped, broken, native, different));
    different = native; different.controller++;
    assert(!nvrmMsiRemapRepairAllowed(remapped, broken, native, different));
    different = native; different.valid = false;
    assert(!nvrmMsiRemapBaseline(remapped, different));
    different = native; different.count = 401;
    assert(!nvrmMsiAssignmentValid(different));
    different = native; different.index = 512;
    assert(!nvrmMsiAssignmentValid(different));
    auto altered = broken; altered.mask = 1;
    assert(!nvrmMsiRemapRepairAllowed(remapped, altered, native, native));
    altered = broken; altered.control &= ~1u;
    assert(!nvrmMsiRemapRepairAllowed(remapped, altered, native, native));
    altered = broken; altered.data = 1;
    assert(!nvrmMsiRemapRepairAllowed(remapped, altered, native, native));
    altered = broken; altered.high = 1;
    assert(!nvrmMsiRemapRepairAllowed(remapped, altered, native, native));
    altered = broken; altered.capability += 4;
    assert(!nvrmMsiRemapRepairAllowed(remapped, altered, native, native));
    altered = broken; altered.identity ^= 0x10000;
    assert(!nvrmMsiRemapRepairAllowed(remapped, altered, native, native));
    altered = broken; altered.address = nvrmMsiRemapAddress(116);
    assert(!nvrmMsiRemapRepairAllowed(remapped, altered, native, native));
    native.index = 125;
    remapped.address = 0xfee00fb8;
    broken.address = 0xfee60eb8;
    assert(nvrmMsiRemapIndex(broken.address) == 0x3075);
    assert(nvrmMsiRemapRepairAllowed(remapped, broken, native, native));
    assert(nvrmMsiRemapIndex(nvrmMsiRemapAddress(0xffff)) == 0xffff);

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
