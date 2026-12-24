#pragma once

// A narrowly scoped diagnostic repair of a direct physical xAPIC MSI route.
// The native audio driver owns the vector, message data, mask and ISR.
struct NvrmHdaMsiRoute {
    unsigned identity, capability, control, address, high, data, mask;
    bool valid;
};

// The awake snapshot is an operational DMA baseline. A PCI configuration
// restore, however, must also work before the native driver enables DMA.
// Memory decode, D0 and a readable command register remain required.
static inline bool nvrmMsiConfigReadable(unsigned command, unsigned pmcsr, bool requireBusMaster)
{
    return command != 0xffffu && (pmcsr & 3u) == 0 &&
        (command & 2u) && (!requireBusMaster || (command & 4u));
}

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

// Firmware may expose inactive ACPI processor placeholders. Count only the
// fully registered CPUs, and require agreement with the kernel's CPU count.
struct NvrmMsiCpuTable {
    unsigned count = 0, placeholders = 0;
    unsigned long long logical = 0, apic[4] = {};

    bool add(bool hasApic, unsigned long long a, bool hasLogical, unsigned long long n)
    {
        if (!hasApic && !hasLogical) { placeholders++; return true; }
        if (!hasApic || !hasLogical || a >= 256 || n >= 64) return false;
        const auto bit = 1ull << (a % 64), cpuBit = 1ull << n;
        if ((apic[a / 64] & bit) || (logical & cpuBit)) return false;
        apic[a / 64] |= bit;
        logical |= cpuBit;
        count++;
        return true;
    }

    bool complete(int expected) const
    {
        return expected > 0 && expected <= 64 && count == (unsigned)expected &&
            logical == (~0ull >> (64 - count));
    }

    bool contains(unsigned a) const
    {
        return a < 256 && (apic[a / 64] & (1ull << (a % 64)));
    }
};
