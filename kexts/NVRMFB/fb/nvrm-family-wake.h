#pragma once

// Device power, GPU resume, and root-domain completion can arrive on different threads.
// Publish those events atomically and claim the owed family wake only under the FB gate.
class NVRMFamilyWakeState {
public:
    enum Event { RootWillSleep, GpuStandby, GpuResumed, GpuLost, DisplayOff, DisplayOn, RootPoweredOn };
    enum Bits : unsigned {
        kPending = 1u, kGpuReady = 2u, kRootReady = 4u, kDisplayOn = 8u,
        kRootTransition = 16u, kDelivering = 32u
    };

    unsigned advance(Event event)
    {
        unsigned old = snapshot(), next;
        do {
            next = old;
            switch (event) {
            case RootWillSleep: next = (old | kRootTransition) & ~kRootReady; break;
            case GpuStandby: next = (old | kPending | kRootTransition) & ~(kGpuReady | kRootReady); break;
            case GpuResumed: next |= kGpuReady; break;
            case GpuLost: next &= ~kGpuReady; break;
            case DisplayOff: next &= ~kDisplayOn; break;
            case DisplayOn: next |= kDisplayOn; break;
            case RootPoweredOn: next = (old | kRootReady) & ~kRootTransition; break;
            }
        } while (!__atomic_compare_exchange_n(&state, &old, next, false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE));
        return next;
    }

    static bool hasPending(unsigned bits) { return bits & kPending; }
    static bool isReady(unsigned bits)
    {
        return (bits & (kPending | kGpuReady | kRootReady | kDisplayOn)) ==
                       (kPending | kGpuReady | kRootReady | kDisplayOn) && !(bits & kDelivering);
    }

    bool pending() const { return hasPending(snapshot()); }
    bool ready() const { return isReady(snapshot()); }
    bool gpuReady() const { return snapshot() & kGpuReady; }
    // Codec topology reads are optional work. They must wait until the system power transition
    // and the required framebuffer notifications are complete. Ordinary DPMS and boot can probe.
    static bool audioBlocked(unsigned bits) { return bits & (kRootTransition | kPending | kDelivering); }
    bool audioBlocked() const { return audioBlocked(snapshot()); }

    bool claim()
    {
        unsigned old = snapshot();
        while (isReady(old)) {
            if (__atomic_compare_exchange_n(&state, &old, (old & ~kPending) | kDelivering,
                                            false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE))
                return true;
        }
        return false;
    }

    void complete() { __atomic_fetch_and(&state, ~kDelivering, __ATOMIC_ACQ_REL); }

private:
    unsigned snapshot() const { return __atomic_load_n(&state, __ATOMIC_ACQUIRE); }
    unsigned state = kDisplayOn;
};
