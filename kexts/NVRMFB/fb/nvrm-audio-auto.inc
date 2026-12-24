// Kernel extensions still use IOPCIDevice; PCIDriverKit is a DriverKit API.
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
#include <IOKit/pci/IOPCIDevice.h>
static IOPCIDevice *audioGpu(IORegistryEntry *entry)
{
    for (; entry; entry = entry->getParentEntry(gIOServicePlane)) {
        auto pci = OSDynamicCast(IOPCIDevice, entry);
        if (pci && (pci->configRead32(kIOPCIConfigClassCode) >> 24) == 3) return pci;
    }
    return nullptr;
}

static IOService *audioTopologyService(IORegistryEntry *entry)
{
    auto gpu = audioGpu(entry);
    if (!gpu) return nullptr;
    OSDictionary *match = IOService::serviceMatching(NMHDA_TOPOLOGY_SERVICE);
    if (!match) return nullptr;
    OSIterator *it = IOService::getMatchingServices(match);
    match->release();
    if (!it) return nullptr;
    IOService *found = nullptr;
    while (auto object = it->getNextObject()) {
        auto service = OSDynamicCast(IOService, object);
        auto controller = service ? service->getProvider() : nullptr;
        auto hda = controller ? OSDynamicCast(IOPCIDevice, controller->getProvider()) : nullptr;
        if (hda && hda->getBusNumber() == gpu->getBusNumber() &&
            hda->getDeviceNumber() == gpu->getDeviceNumber() &&
            hda->getParentEntry(gIOServicePlane) == gpu->getParentEntry(gIOServicePlane)) {
            service->retain(); found = service; break;
        }
    }
    it->release();
    return found;
}

#include "nvrm-hda-trace.h"

// Resolve only the NVIDIA HD-audio function behind the same PCI provider as this GPU.
// The native driver retains ownership of its register and DMA state.
void NVRMNVDAFramebuffer::traceHdaController(const char *phase, unsigned token)
{
    auto gpu = audioGpu(getProvider());
    auto parent = gpu ? gpu->getParentEntry(gIOServicePlane) : nullptr;
    OSIterator *it = parent ? parent->getChildIterator(gIOServicePlane) : nullptr;
    IOPCIDevice *hda = nullptr;
    while (it) {
        OSObject *object = it->getNextObject();
        if (!object) break;
        auto pci = OSDynamicCast(IOPCIDevice, object);
        if (!pci || pci->getBusNumber() != gpu->getBusNumber() ||
            pci->getDeviceNumber() != gpu->getDeviceNumber() || pci->getFunctionNumber() != 1 ||
            pci->configRead16(0) != 0x10de ||
            (pci->configRead32(kIOPCIConfigClassCode) >> 8) != 0x040300) continue;
        hda = pci; hda->retain(); break;
    }
    OSSafeReleaseNULL(it);
    if (!hda) { FBLOG("HDA trace %s: matching PCI audio function unavailable", phase); return; }
    NVRMCallReference ref(hda);
    UInt8 pm = 0, msi = 0;
    hda->findPCICapability(kIOPCIPowerManagementCapability, &pm);
    hda->findPCICapability(kIOPCIMSICapability, &msi);
    const unsigned command = hda->configRead16(kIOPCIConfigCommand);
    const unsigned pmcsr = pm ? hda->configRead16(pm + 4) : 0xffff;
    const unsigned msiCtl = msi ? hda->configRead16(msi + 2) : 0xffff;
    FBLOG("HDA trace %s PCI: CMD=%04x PMCSR=%04x MSICTL=%04x", phase, command, pmcsr, msiCtl);
    // Enable alone does not establish a usable MSI route. Read the message and,
    // where supported, vector mask and pending bits. Never replay the message.
    if (msi >= 0x40 && msi <= 0xe8 && !(msi & 3) && msiCtl != 0xffff) {
        const auto layout = nvrmMsiLayout(msiCtl);
        const UInt32 addressLow = hda->configRead32(msi + 4);
        const UInt32 addressHigh = layout.wide ? hda->configRead32(msi + 8) : 0;
        const unsigned message = hda->configRead16(static_cast<UInt8>(msi + layout.data));
        const UInt32 mask = layout.maskable ? hda->configRead32(static_cast<UInt8>(msi + layout.mask)) : 0;
        const UInt32 pending = layout.maskable ? hda->configRead32(static_cast<UInt8>(msi + layout.pending)) : 0;
        FBLOG("HDA trace %s MSI: ADDR=%08x:%08x DATA=%04x maskable=%u MASK=%08x PENDING=%08x",
              phase, addressHigh, addressLow, message, (unsigned)layout.maskable, mask, pending);
    }
    // Never force D0 or enable decode. Skip an unavailable, disabled or unassigned BAR.
    const UInt32 raw = hda->configRead32(kIOPCIConfigBaseAddress0);
    if (!nvrmHdaReadable(command, pmcsr) || raw == 0xffffffffu || (raw & 1u)) return;
    uint64_t bar = raw & ~0xfull;
    const bool wideBar = (raw & 6u) == 4u;
    const UInt32 high = wideBar ? hda->configRead32(kIOPCIConfigBaseAddress0 + 4) : 0;
    bar |= (uint64_t)high << 32;
    if (!bar || __atomic_load_n(&fHdaTraceToken, __ATOMIC_ACQUIRE) != token) return;
    IOMemoryMap *mapping = hda->mapDeviceMemoryWithRegister(kIOPCIConfigBaseAddress0,
                                                          kIOMapInhibitCache | kIOMapReadOnly);
    if (!mapping) { FBLOG("HDA trace %s: read-only BAR mapping unavailable", phase); return; }
    NVRMCallReference mapRef(mapping);
    if (mapping->getLength() < 0x5e || mapping->getPhysicalAddress() != bar ||
        !mapping->getVirtualAddress() || hda->configRead32(kIOPCIConfigBaseAddress0) != raw ||
        (wideBar && hda->configRead32(kIOPCIConfigBaseAddress0 + 4) != high) ||
        OSAddAtomic(0, &fStopping) || __atomic_load_n(&fHdaTraceToken, __ATOMIC_ACQUIRE) != token ||
        !nvrmHdaReadable(hda->configRead16(kIOPCIConfigCommand), pm ? hda->configRead16(pm + 4) : 0xffff)) {
        FBLOG("HDA trace %s: BAR or power changed; MMIO skipped", phase);
        return;
    }
    struct Reader {
        const volatile uint8_t *base;
        unsigned read8(unsigned off) { return base[off]; }
        unsigned read16(unsigned off) { return *reinterpret_cast<const volatile uint16_t *>(base + off); }
        unsigned read32(unsigned off) { return *reinterpret_cast<const volatile uint32_t *>(base + off); }
    } reader{reinterpret_cast<const volatile uint8_t *>(mapping->getVirtualAddress())};
    const auto v = nvrmReadHdaSnapshot(reader);
    FBLOG("HDA trace %s controller: GCAP=%04x GCTL=%08x STATESTS=%04x INTCTL=%08x INTSTS=%08x WALLCLK=%08x",
          phase, v.gcap, v.gctl, v.statests, v.intctl, v.intsts, v.wallclk);
    FBLOG("HDA trace %s rings: CORBWP=%04x CORBRP=%04x CORBCTL=%02x CORBSTS=%02x RIRBWP=%04x RINTCNT=%04x RIRBCTL=%02x RIRBSTS=%02x",
          phase, v.corbwp, v.corbrp, v.corbctl, v.corbsts, v.rirbwp, v.rintcnt, v.rirbctl, v.rirbsts);
}

void NVRMNVDAFramebuffer::armHdaTrace(unsigned phase, uint64_t deadline)
{
    if (!fHdaTraceCall) return;
    unsigned old = __atomic_load_n(&fHdaTraceToken, __ATOMIC_ACQUIRE);
    // A generation change invalidates callbacks from a previous sleep.
    while (!__atomic_compare_exchange_n(&fHdaTraceToken, &old, ((old & ~7u) + 8u) | phase,
                                        false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {}
    if (phase) scheduleCall(fHdaTraceCall, deadline);
}

void NVRMNVDAFramebuffer::hdaTraceFire(thread_call_param_t p0, thread_call_param_t)
{
    auto me = static_cast<NVRMNVDAFramebuffer *>(p0);
    NVRMCallReference reference(me);
    unsigned token = __atomic_load_n(&me->fHdaTraceToken, __ATOMIC_ACQUIRE);
    const unsigned phase = token & 7u;
    if (!phase || OSAddAtomic(0, &me->fStopping)) return;
    if (phase == 1 ? !me->fFamilyWake.audioBlocked() : me->fFamilyWake.gpuReady()) {
        if (phase == 1) me->snapshotHdaMsi(false);
        const char *label = phase == 1 ? "baseline" : phase == 2 ? "resume" : phase == 3 ? "wake+10s" : "wake+12s";
        // Separate worker, outside the framebuffer and display gates.
        me->traceHdaController(label, token);
    }
    const unsigned nextPhase = phase == 2 ? 3 : phase == 3 ? 4 : 0;
    if (__atomic_compare_exchange_n(&me->fHdaTraceToken, &token, (token & ~7u) | nextPhase,
                                     false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE) && nextPhase) {
        uint64_t deadline;
        clock_interval_to_deadline(phase == 2 ? 10 : 2, kSecondScale, &deadline);
        me->scheduleCall(me->fHdaTraceCall, deadline);
    }
}

// Reuse the normal active-HDA baseline and the early system sleep notification.
// The NVRM provider snapshots PCI config only; no graphics or display gate.
void NVRMNVDAFramebuffer::snapshotHdaMsi(bool willSleep, bool wakeComplete)
{
    if (!fHdaTraceCall || OSAddAtomic(0, &fStopping)) return;
    IOService *rm = getProvider();
    while (rm && strcmp(rm->getMetaClass()->getClassName(), "NVRM") != 0) rm = rm->getProvider();
    const OSSymbol *fn = OSSymbol::withCString(wakeComplete ? "NVRMHdaMsiWakeComplete" : "NVRMHdaMsiSnapshot");
    if (rm && fn) rm->callPlatformFunction(fn, false, (void *)(uintptr_t)willSleep, nullptr, nullptr, nullptr);
    OSSafeReleaseNULL(fn);
}

static bool audioCodecValid(OSData *data)
{
    if (!data || data->getLength() != 4) return false;
    auto bytes = static_cast<const uint8_t *>(data->getBytesNoCopy());
    return nvrm_audio_codec_valid(bytes, data->getLength());
}

void NVRMNVDAFramebuffer::publishDisplayAudioProperties()
{
    NVRMDisplayGate gate;
    clearDisplayAudioProperties();
    fAudioAttempt = 0;
    if (fInternal || fDpyLost || fEdidSize < 128 || OSAddAtomic(0, &fStopping)) return;
    if (!fAudioCall) fAudioCall = nvrmfbCall(audioFire, this);
    if (!fAudioReady) {
        OSDictionary *match = IOService::serviceMatching(NMHDA_TOPOLOGY_SERVICE);
        if (match) { fAudioReady = IOService::addMatchingNotification(gIOFirstMatchNotification,
            match, audioReady, this, nullptr); match->release(); }
    }
    if (!fCodecReady) {
        OSDictionary *match = IOService::serviceMatching("IOHDACodecDevice");
        if (match) { fCodecReady = IOService::addMatchingNotification(gIOFirstMatchNotification,
            match, audioReady, this, nullptr); match->release(); }
    }
    if (fAudioCall) scheduleCall(fAudioCall, 0);
}

void NVRMNVDAFramebuffer::refreshDisplayAudioProperties()
{
    NVRMDisplayGate gate;
    if (fInternal || fDpyLost || fEdidSize < 128 || OSAddAtomic(0, &fStopping)) return;
    if (!fAudioCall) fAudioCall = nvrmfbCall(audioFire, this);
    if (!fAudioCall) return;
    ++fAudioGeneration;
    fAudioAttempt = 0;
    scheduleCall(fAudioCall, 0);
}

bool NVRMNVDAFramebuffer::audioReady(void *target, void *, IOService *, IONotifier *)
{
    auto me = static_cast<NVRMNVDAFramebuffer *>(target);
    NVRMDisplayGate gate;
    if (me->fAudioCall && !OSAddAtomic(0, &me->fStopping)) {
        ++me->fAudioGeneration; me->fAudioAttempt = 0;
        me->scheduleCall(me->fAudioCall, 0);
    }
    return true;
}

void NVRMNVDAFramebuffer::audioFire(thread_call_param_t p0, thread_call_param_t)
{
    auto me = static_cast<NVRMNVDAFramebuffer *>(p0);
    NVRMCallReference reference(me);
    uint64_t generation;
    {
        NVRMDisplayGate gate;
        if (OSAddAtomic(0, &me->fStopping) || me->fDpyLost) return;
        if (me->fFamilyWake.audioBlocked()) {
            FBLOG("wake trace: head %u codec topology probe deferred during system power transition", me->fHead);
            return;
        }
        generation = me->fAudioGeneration;
    }
    // HDA may wait for its work loop. Never hold the display gate across this call.
    OSData *data = nullptr;
    auto service = audioTopologyService(me->getProvider());
    if (service) {
        // Service discovery can take time. Recheck before issuing codec verbs, and again
        // before consuming the snapshot in case another sleep began while a read was active.
        if (me->fFamilyWake.audioBlocked() || OSAddAtomic(0, &me->fStopping)) {
            service->release();
            return;
        }
        const OSSymbol *name = OSSymbol::withCString(NMHDA_TOPOLOGY_READ);
        if (name) {
            FBLOG("wake trace: head %u codec topology probe entry, tid %llu", me->fHead,
                  (unsigned long long)thread_tid(current_thread()));
            IOReturn result = service->callPlatformFunction(name, false, &generation, &data, nullptr, nullptr);
            FBLOG("wake trace: head %u codec topology probe returned 0x%x", me->fHead, result);
            name->release();
        }
        service->release();
    }
    bool notify = false;
    {
        NVRMDisplayGate gate;
        if (OSAddAtomic(0, &me->fStopping) || me->fFamilyWake.audioBlocked() ||
            me->fDpyLost || generation != me->fAudioGeneration ||
            me->fIndex >= (unsigned)gNDpy) { OSSafeReleaseNULL(data); return; }
        auto &display = gDpy[me->fIndex];
        NvKmsKapiConnectorInfo connector = {};
        bool haveConnector = me->fKms->getConnectorInfo(me->fDev, me->fConnector, &connector);
        unsigned external = 0;
        for (int i = 0; i < gNDpy; ++i)
            if (gDpy[i].connected && !gDpy[i].internal) ++external;
        OSData *explicitCodec = nullptr;
        bool error = false;
        OSObject *overrideObject = me->copyProperty("NVRMFBDisplayAudioOverrides");
        if (overrideObject) {
            auto entries = OSDynamicCast(OSArray, overrideObject);
            if (!entries || !haveConnector) error = true;
            for (unsigned i = 0; entries && i < entries->getCount(); ++i) {
                auto item = OSDynamicCast(OSDictionary, entries->getObject(i));
                auto index = item ? OSDynamicCast(OSNumber, item->getObject("PhysicalIndex")) : nullptr;
                auto codec = item ? OSDynamicCast(OSData, item->getObject("CodecInfo")) : nullptr;
                if (!index || index->unsigned64BitValue() > 0xffffffffu || !audioCodecValid(codec)) { error = true; break; }
                for (unsigned j = 0; j < i; ++j) {
                    auto old = OSDynamicCast(OSDictionary, entries->getObject(j));
                    auto oldIndex = old ? OSDynamicCast(OSNumber, old->getObject("PhysicalIndex")) : nullptr;
                    auto oldCodec = old ? OSDynamicCast(OSData, old->getObject("CodecInfo")) : nullptr;
                    if (oldIndex && (oldIndex->unsigned64BitValue() == index->unsigned64BitValue() ||
                        (oldCodec && oldCodec->isEqualTo(codec)))) error = true;
                }
                if (index->unsigned64BitValue() == connector.physicalIndex) explicitCodec = codec;
            }
        }
        OSObject *legacy = external == 1 ? me->copyProperty("NVRMFBDisplayAudioCodecInfo") : nullptr;
        if (!explicitCodec && legacy) {
            explicitCodec = OSDynamicCast(OSData, legacy);
            if (!audioCodecValid(explicitCodec)) error = true;
        }
        const char *source = error ? "invalid-configuration" : "unmatched";
        uint8_t chosen[4] = {};
        bool valid = false;
        if (!error && explicitCodec) {
            memcpy(chosen, explicitCodec->getBytesNoCopy(), 4);
            valid = true; source = legacy == explicitCodec ? "legacy-override" : "connector-override";
        }
        const NMHDATopology *topology = data && data->getLength() == sizeof(NMHDATopology) ?
            static_cast<const NMHDATopology *>(data->getBytesNoCopy()) : nullptr;
        if (topology && !nvrm_audio_snapshot_current(topology->version, topology->generation, generation,
            topology->unavailable, topology->truncated, topology->count)) topology = nullptr;
        if (!valid && !error && !display.mst && topology) {
            struct Identities {
                nvrm_audio_identity displays[NVKMS_KAPI_MAX_CONNECTORS * 2];
                nvrm_audio_identity pins[NMHDA_MAX_PINS];
            };
            auto identities = static_cast<Identities *>(IOMalloc(sizeof(Identities)));
            if (identities) {
            bzero(identities, sizeof *identities);
            auto displays = identities->displays;
            auto pins = identities->pins;
            for (int i = 0; i < gNDpy; ++i) {
                auto &d = gDpy[i];
                uint8_t eld[NVRM_ELD_MAX];
                if (!d.connected || d.internal || d.mst) continue;
                size_t size = nvrm_build_eld(d.edid, d.edidSize,
                    d.hdaConnectorType == 0x800 ? NVRM_ELD_CONN_HDMI : NVRM_ELD_CONN_DP, eld);
                nvrm_audio_identity_parse(eld, size, displays + i);
            }
            for (unsigned i = 0; i < topology->count; ++i) {
                auto &pin = topology->pins[i];
                bool reserved = false;
                auto entries = OSDynamicCast(OSArray, overrideObject);
                for (unsigned j = 0; entries && j < entries->getCount(); ++j) {
                    auto item = OSDynamicCast(OSDictionary, entries->getObject(j));
                    auto value = item ? OSDynamicCast(OSData, item->getObject("CodecInfo")) : nullptr;
                    if (!audioCodecValid(value)) continue;
                    auto bytes = static_cast<const uint8_t *>(value->getBytesNoCopy());
                    if (bytes[0] == pin.codec && bytes[1] == pin.function && bytes[2] == pin.pin) reserved = true;
                }
                if (reserved) continue;
                if ((pin.sense & 0xc0000000u) == 0xc0000000u && pin.eldSize <= NMHDA_ELD_BYTES)
                    nvrm_audio_identity_parse(pin.eld, pin.eldSize, pins + i);
            }
            int pin = nvrm_audio_unique_match(displays, (size_t)gNDpy, me->fIndex, pins, topology->count);
            if (pin >= 0) {
                chosen[0] = topology->pins[pin].codec; chosen[1] = topology->pins[pin].function;
                chosen[2] = topology->pins[pin].pin; valid = true; source = "automatic";
            }
            IOFree(identities, sizeof *identities);
            }
        }
        if (!valid && nvrm_audio_fallback_allowed(external, display.mst, error)) {
            // One external display: the pin that reports presence is its pin; pin 4 only when that is not decisive.
            int present = -1;
            if (topology) {
                uint32_t sense[NMHDA_MAX_PINS] = {};
                for (unsigned i = 0; i < topology->count && i < NMHDA_MAX_PINS; ++i) sense[i] = topology->pins[i].sense;
                present = nvrm_audio_presence_pin(sense, topology->count);
            }
            if (present >= 0) {
                chosen[0] = topology->pins[present].codec; chosen[1] = topology->pins[present].function;
                chosen[2] = topology->pins[present].pin; source = "fallback-presence";
            } else {
                chosen[1] = 1; chosen[2] = 4; source = "fallback-04";
            }
            valid = true;
        }
        if (!valid && !error && display.mst) source = "mst-unsupported";
        bool changed = me->fAudioValid != valid || memcmp(me->fAudioCodec, chosen, 4);
        me->fAudioValid = valid; memcpy(me->fAudioCodec, chosen, 4);
        me->setProperty("NVRMFBDisplayAudioSource", source);
        me->setProperty("NVRMFBDisplayAudioProbe", topology ? "available" : "unavailable");
        me->setProperty("NVRMFBDisplayAudioGeneration", generation, 64);
        if (haveConnector) me->setProperty("NVRMFBDisplayAudioPhysicalIndex", connector.physicalIndex, 32);
        me->publishDisplayAudioPropertiesNow(haveConnector ? &connector : nullptr);
        if (changed) FBLOG("fb%u dpy 0x%x connector 0x%x audio %s codec %u fg %u pin 0x%x",
            me->fIndex, me->fDisplay, me->fConnector, source, chosen[0], chosen[1], chosen[2]);
        notify = changed;
        if (!error && !explicitCodec && !display.mst && strcmp(source, "automatic") != 0 &&
            me->fAudioAttempt++ < 6) {
            uint64_t deadline; clock_interval_to_deadline(300, kMillisecondScale, &deadline);
            me->scheduleCall(me->fAudioCall, deadline);
        }
        OSSafeReleaseNULL(legacy); OSSafeReleaseNULL(overrideObject);
    }
    OSSafeReleaseNULL(data);
    if (notify) me->notifyConnectionChanged(0);
}
#pragma clang diagnostic pop
