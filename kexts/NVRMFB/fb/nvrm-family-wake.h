#pragma once

// Device power, GPU resume, and root-domain completion can arrive on different threads.
// Publish those events atomically and claim the owed family wake only under the FB gate.
class NVRMFamilyWakeState {
public:
    enum Event { RootWillSleep, GpuStandby, GpuResumed, GpuLost, DisplayOff, DisplayOn, RootPoweredOn };
    enum Bits : unsigned { kPending = 1u, kGpuReady = 2u, kRootReady = 4u, kDisplayOn = 8u };

    unsigned advance(Event event)
    {
        unsigned old = snapshot(), next;
        do {
            next = old;
            switch (event) {
            case RootWillSleep: next &= ~kRootReady; break;
            case GpuStandby: next = (old | kPending) & ~(kGpuReady | kRootReady); break;
            case GpuResumed: next |= kGpuReady; break;
            case GpuLost: next &= ~kGpuReady; break;
            case DisplayOff: next &= ~kDisplayOn; break;
            case DisplayOn: next |= kDisplayOn; break;
            case RootPoweredOn: next |= kRootReady; break;
            }
        } while (!__atomic_compare_exchange_n(&state, &old, next, false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE));
        return next;
    }

    static bool hasPending(unsigned bits) { return bits & kPending; }
    static bool isReady(unsigned bits)
    {
        return (bits & (kPending | kGpuReady | kRootReady | kDisplayOn)) ==
                       (kPending | kGpuReady | kRootReady | kDisplayOn);
    }

    bool pending() const { return hasPending(snapshot()); }
    bool ready() const { return isReady(snapshot()); }

    bool claim()
    {
        unsigned old = snapshot();
        while (isReady(old)) {
            if (__atomic_compare_exchange_n(&state, &old, old & ~kPending, false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE))
                return true;
        }
        return false;
    }

private:
    unsigned snapshot() const { return __atomic_load_n(&state, __ATOMIC_ACQUIRE); }
    unsigned state = kDisplayOn;
};
