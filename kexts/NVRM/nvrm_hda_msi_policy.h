#pragma once

// A narrowly scoped diagnostic repair of a direct physical xAPIC MSI route.
// The native audio driver owns the vector, message data, mask and ISR.
struct NvrmHdaMsiRoute {
    unsigned identity, capability, control, address, high, data, mask;
    bool valid;
};

static inline unsigned nvrmMsiDestination(const NvrmHdaMsiRoute &route)
{
    return (route.address >> 12) & 0xffu;
}

static inline bool nvrmMsiDirect(const NvrmHdaMsiRoute &route)
{
    return route.valid && (route.identity & 0xffffu) == 0x10deu &&
        (route.control & 0x1f0u) == 0x180u && // 64-bit, maskable, one enabled vector
        route.high == 0 && (route.address & 0xfff00fffu) == 0xfee00000u &&
        (route.data & 0x700u) == 0 && (route.data & 0xffu) >= 0x20u;
}

static inline bool nvrmMsiRepairAllowed(const NvrmHdaMsiRoute &saved,
                                       const NvrmHdaMsiRoute &current,
                                       bool savedCpuPresent, bool currentCpuPresent)
{
    return nvrmMsiDirect(saved) && nvrmMsiDirect(current) &&
        saved.identity == current.identity && saved.capability == current.capability &&
        (saved.control & ~1u) == (current.control & ~1u) &&
        (current.control & 1u) && current.mask == 0 &&
        saved.data == current.data && savedCpuPresent && !currentCpuPresent;
}
