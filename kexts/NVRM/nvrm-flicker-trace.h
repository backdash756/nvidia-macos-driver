#pragma once

// Included once per kext. Addresses stay in a privileged, opt-in snapshot.
enum NMFlickerEvent : uint32_t {
    NM_PRESENT = 1, NM_BACKING, NM_QUEUE, NM_WORKER, NM_RENDER_READY, NM_FLIP_RETURN,
    NM_TRANSACTION_DONE, NM_COPY_READY, NM_COPY_START, NM_COPY_DONE, NM_HOME_RETURN,
    NM_ACCEL_RETIRE, NM_RELEASE, NM_CACHE_HIT, NM_CACHE_NEW, NM_CACHE_EVICT,
    NM_COMMIT, NM_ACCEPT, NM_LATCH, NM_FLIP_EVENT, NM_REQUEST, NM_COPY_HELD, NM_GRANT, NM_GPU_MARK, NM_FLIP_FALLBACK, NM_TOPOLOGY,
    NM_HW_VBLANK, NM_DELIVER_VBLANK, NM_TIMER_VBLANK, NM_CURSOR_COMMIT, NM_HEAD_CONTROL, NM_DIRECT_HELD = 32, NM_DISPLAY_GATE = 34
};
struct NMFlickerRecord {
    uint64_t serial, ticks, sequence, memory, surface, address, cookie;
    uint32_t event, head, sid, detail;
};
static_assert(sizeof(NMFlickerRecord) == 72, "Trace export layout");
struct NMFlickerLink {
    uint64_t sequence, address;
    uint32_t sid, pipe;
};
static constexpr unsigned kNMFlickerCapacity = 4096;
static NMFlickerRecord gNMFlicker[kNMFlickerCapacity];
static uint64_t gNMFlickerSerial;
static int gNMFlickerEnable;
static IOSimpleLock *gNMFlickerLock;
static bool nmFlickerEnabled()
{
    return __atomic_load_n(&gNMFlickerEnable, __ATOMIC_RELAXED) != 0;
}
static void nmFlickerInit()
{
    if (gNMFlickerLock) return;
    IOSimpleLock *lock = IOSimpleLockAlloc();
    if (lock && !OSCompareAndSwapPtr(nullptr, lock, (void *volatile *)&gNMFlickerLock)) IOSimpleLockFree(lock);
}
static void nmFlicker(NMFlickerEvent event, unsigned head, uint64_t sequence = 0, unsigned sid = 0,
                      const void *memory = nullptr, const void *surface = nullptr,
                      uint64_t address = 0, uint64_t cookie = 0, uint32_t detail = 0)
{
    if (!nmFlickerEnabled() || !gNMFlickerLock) return;
    IOInterruptState state = IOSimpleLockLockDisableInterrupt(gNMFlickerLock);
    uint64_t serial = ++gNMFlickerSerial;
    NMFlickerRecord &r = gNMFlicker[serial % kNMFlickerCapacity];
    r.serial = serial; r.ticks = mach_absolute_time(); r.sequence = sequence;
    r.memory = (uintptr_t)memory; r.surface = (uintptr_t)surface; r.address = address; r.cookie = cookie;
    r.event = event; r.head = head; r.sid = sid; r.detail = detail;
    IOSimpleLockUnlockEnableInterrupt(gNMFlickerLock, state);
}
static int nmFlickerEnableHandler SYSCTL_HANDLER_ARGS
{
    if (kauth_getuid() != 0) return EPERM;
    int value = __atomic_load_n(&gNMFlickerEnable, __ATOMIC_RELAXED);
    int error = sysctl_handle_int(oidp, &value, 0, req);
    if (error || !req->newptr) return error;
    if (value != 0 && value != 1) return EINVAL;
    if (!gNMFlickerLock) return ENOMEM;
    __atomic_store_n(&gNMFlickerEnable, value, __ATOMIC_RELAXED);
    return 0;
}
static int nmFlickerRead SYSCTL_HANDLER_ARGS
{
    if (kauth_getuid() != 0) return EPERM;
    if (!gNMFlickerLock) return ENOMEM;
    IOInterruptState state = IOSimpleLockLockDisableInterrupt(gNMFlickerLock);
    uint64_t end = gNMFlickerSerial;
    IOSimpleLockUnlockEnableInterrupt(gNMFlickerLock, state);
    uint64_t begin = end > kNMFlickerCapacity ? end - kNMFlickerCapacity : 0;
    if (!req->oldptr) { req->oldidx += kNMFlickerCapacity * sizeof(NMFlickerRecord); return 0; }
    const size_t bytes = (end - begin) * sizeof(NMFlickerRecord);
    if (!bytes) return 0;
    auto *snapshot = static_cast<NMFlickerRecord *>(IOMalloc(bytes));
    if (!snapshot) return ENOMEM;
    unsigned count = 0;
    for (uint64_t serial = begin + 1; serial <= end; ++serial) {
        state = IOSimpleLockLockDisableInterrupt(gNMFlickerLock);
        const NMFlickerRecord &r = gNMFlicker[serial % kNMFlickerCapacity];
        if (r.serial == serial) snapshot[count++] = r;
        IOSimpleLockUnlockEnableInterrupt(gNMFlickerLock, state);
    }
    int error = SYSCTL_OUT(req, snapshot, count * sizeof(*snapshot));
    IOFree(snapshot, bytes);
    return error;
}
