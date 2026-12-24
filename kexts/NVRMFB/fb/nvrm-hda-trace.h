#pragma once

// Standard HD-audio controller registers only. No codec verbs, DMA memory,
// register writes, interrupt acknowledgements or immediate-command accesses.
struct NVRMHdaSnapshot {
    unsigned gcap, gctl, statests, intctl, intsts, wallclk;
    unsigned corbwp, corbrp, corbctl, corbsts;
    unsigned rirbwp, rintcnt, rirbctl, rirbsts;
};

static inline bool nvrmHdaReadable(unsigned command, unsigned pmcsr)
{
    return command != 0xffff && (command & 2) && pmcsr != 0xffff && !(pmcsr & 3);
}

template <typename Reader>
static inline NVRMHdaSnapshot nvrmReadHdaSnapshot(Reader &reg)
{
    return {
        reg.read16(0x00), reg.read32(0x08), reg.read16(0x0e),
        reg.read32(0x20), reg.read32(0x24), reg.read32(0x30),
        reg.read16(0x48), reg.read16(0x4a), reg.read8(0x4c), reg.read8(0x4d),
        reg.read16(0x58), reg.read16(0x5a), reg.read8(0x5c), reg.read8(0x5d)
    };
}

// Conventional PCI MSI capability offsets depend on the 64-bit-address flag.
struct NVRMMsiLayout {
    unsigned data, mask, pending;
    bool wide, maskable;
};
static inline NVRMMsiLayout nvrmMsiLayout(unsigned control)
{
    const bool wide = control & 0x80;
    return {wide ? 0xcu : 0x8u, wide ? 0x10u : 0xcu, wide ? 0x14u : 0x10u,
            wide, (control & 0x100u) != 0};
}
