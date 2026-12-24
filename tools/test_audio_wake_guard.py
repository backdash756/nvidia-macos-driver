#!/usr/bin/env python3
"""Exercise the actual NVRMFB codec-probe entry through the production readiness guard."""
import pathlib
import subprocess
import tempfile

root = pathlib.Path(__file__).resolve().parents[1]
src = (root / 'kexts/NVRMFB/fb/nvrm-audio-auto.inc').read_text()
start = src.index('void NVRMNVDAFramebuffer::audioFire(')
end = src.index('    bool notify = false;', start)
# Run the real pre-probe and service-discovery checks; the remaining snapshot
# parsing is tested by the existing audio mapping harnesses.
entry = src[start:end] + '    assert(!data);\n}\n'
fixture = r'''
#include <cassert>
#include <cstdint>
#include <cstdio>
#include "nvrm-family-wake.h"
using thread_call_param_t=void *;
using IOReturn=int;
struct OSSymbol {
    static const OSSymbol *withCString(const char *) { static OSSymbol s; return &s; }
    void release() const {}
};
struct OSData {};
struct NVRMCallReference { explicit NVRMCallReference(void *) {} };
struct NVRMDisplayGate { ~NVRMDisplayGate() {} };
int OSAddAtomic(int, int *n) { return *n; }
static unsigned long long thread_tid(void *) { return 1; }
static void *current_thread() { return nullptr; }
template<typename... T> void FBLOG(const char *, T...) {}
#define NMHDA_TOPOLOGY_READ "NMHDAReadTopology"
using Wake=NVRMFamilyWakeState;
static unsigned probes=0, lookups=0, releases=0;
struct Service {
    IOReturn callPlatformFunction(const OSSymbol *, bool, void *, void *, void *, void *) {
        ++probes; return 0;
    }
    void release() { ++releases; }
};
struct NVRMNVDAFramebuffer {
    Wake fFamilyWake;
    int fStopping=0;
    bool fDpyLost=false;
    unsigned fHead=0;
    uint64_t fAudioGeneration=1;
    bool sleepInLookup=false;
    void *getProvider() { return this; }
    static void audioFire(thread_call_param_t, thread_call_param_t);
};
static Service *audioTopologyService(void *provider) {
    auto *fb=static_cast<NVRMNVDAFramebuffer *>(provider);
    ++lookups;
    if (fb->sleepInLookup) fb->fFamilyWake.advance(Wake::RootWillSleep);
    static Service service;
    return &service;
}
'''
checks = r'''
int main() {
    NVRMNVDAFramebuffer f;
    auto fire=[&]{f.audioFire(&f,nullptr);};
    fire();
    assert(probes==1 && releases==1);
    f.fFamilyWake.advance(Wake::RootWillSleep);
    fire(); assert(probes==1 && lookups==1);
    f.fFamilyWake.advance(Wake::GpuStandby);
    f.fFamilyWake.advance(Wake::GpuResumed);
    f.fFamilyWake.advance(Wake::DisplayOn);
    fire(); assert(probes==1);
    f.fFamilyWake.advance(Wake::RootPoweredOn);
    fire(); assert(probes==1); // Family notifications still owed.
    assert(f.fFamilyWake.claim());
    fire(); assert(probes==1); // Family notifications in progress.
    f.fFamilyWake.complete();
    fire(); assert(probes==2 && releases==2);
    f.sleepInLookup=true;
    fire(); assert(probes==2 && releases==3); // Recheck after matching the service.
    f.sleepInLookup=false;
    f.fFamilyWake.advance(Wake::RootPoweredOn); // Cancelled sleep, no standby.
    fire(); assert(probes==3 && releases==4);
    f.fStopping=1;
    fire(); assert(probes==3);
    puts("PASS: actual codec probe blocked during sleep, GPU resume and family notifications; resumed after completion/cancellation");
}
'''
with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d)
    source = d / 't.cpp'
    source.write_text(fixture + entry + checks)
    subprocess.run(['clang++', '-std=c++17', '-Wall', '-Wextra', '-I',
                    str(root / 'kexts/NVRMFB/fb'), str(source), '-o', str(d / 't')], check=True)
    subprocess.run([str(d / 't')], check=True)
