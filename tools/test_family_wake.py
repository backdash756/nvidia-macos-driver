#!/usr/bin/env python3
"""Exercise the queued family wake readiness and the actual gated notification order."""
import pathlib
import subprocess
import tempfile

root = pathlib.Path(__file__).resolve().parents[1]
src = (root / 'kexts/NVRMFB/fb/nvrm-fb.cpp').read_text()
start = src.index('IOReturn NVRMNVDAFramebuffer::familyDidWakeGated(')
action = src[start:src.index('// NVRM answers', start)]
fixture = r'''
#include <algorithm>
#include <array>
#include <atomic>
#include <cassert>
#include <cstdio>
#include <thread>
#include <vector>
#include "nvrm-family-wake.h"
using SInt32 = int;
using IOReturn = int;
enum { kIOReturnSuccess, kIOReturnNotReady, kIOFBNotifyDidWake, kIOFBNotifyDidPowerOn };
int OSAddAtomic(int, int *n) { return *n; }
template<typename... Args> void FBLOG(const char *, Args...) {}
static unsigned long long thread_tid(void *) { return 1; }
static void *current_thread() { return nullptr; }
struct NVRMNVDAFramebuffer {
    NVRMFamilyWakeState fFamilyWake;
    int fStopping=0, fWillSleepOff=0, fServerConnect=0;
    unsigned fHead=0;
    bool pagingState=false, signalled=false;
    std::vector<int> calls;
    struct Gate {
        NVRMNVDAFramebuffer &fb;
        void commandWakeup(int *event, bool one) {
            assert(event==&fb.fServerConnect && !one && fb.pagingState);
            fb.signalled=true;
            fb.calls.push_back(1);
        }
    } gate{*this};
    Gate *fWakeGate=&gate;
    IOReturn deliverFramebufferNotification(int event, void *info) {
        assert(pagingState && signalled);
        if (event==kIOFBNotifyDidWake) {
            calls.push_back(info ? 2 : 3);
            if (!info && fWillSleepOff) --fWillSleepOff;
        } else {
            assert(event==kIOFBNotifyDidPowerOn);
            calls.push_back(4);
        }
        return kIOReturnSuccess;
    }
    IOReturn familyDidWakeGated(void *, void *, void *, void *);
    IOReturn finish() { return familyDidWakeGated(nullptr,nullptr,nullptr,nullptr); }
};
'''
checks = r'''
int main() {
    using Wake=NVRMFamilyWakeState;
    // All readiness orders: neither DPMS nor boot can manufacture a family wake.
    std::array<Wake::Event,3> events{Wake::GpuResumed,Wake::DisplayOn,Wake::RootPoweredOn};
    do {
        Wake w;
        w.advance(Wake::DisplayOff);
        w.advance(Wake::DisplayOn);
        w.advance(Wake::RootPoweredOn);
        assert(!w.ready() && !w.claim());
        w.advance(Wake::RootWillSleep);
        w.advance(Wake::DisplayOff);
        w.advance(Wake::GpuStandby);
        for (int i=0;i<3;i++) {
            w.advance(events[i]);
            assert(w.ready()==(i==2));
        }
        assert(w.claim() && !w.claim() && !w.pending());
    } while (std::next_permutation(events.begin(),events.end()));
    // A dark wake can return to sleep before the display or the root completion arrives.
    Wake w;
    w.advance(Wake::GpuStandby);
    w.advance(Wake::DisplayOff);
    w.advance(Wake::GpuResumed);
    assert(!w.ready() && w.pending());
    w.advance(Wake::RootPoweredOn);
    assert(!w.ready());
    w.advance(Wake::RootWillSleep);
    w.advance(Wake::GpuStandby);
    w.advance(Wake::DisplayOn);
    w.advance(Wake::GpuResumed);
    assert(!w.claim());
    w.advance(Wake::RootPoweredOn);
    w.advance(Wake::GpuLost);
    assert(!w.claim() && w.pending());
    w.advance(Wake::GpuResumed);
    assert(w.ready());
    // Concurrent workers cannot both claim one system wake.
    std::atomic<int> claimed{0};
    std::thread a([&]{ claimed+=w.claim(); });
    std::thread b([&]{ claimed+=w.claim(); });
    a.join(); b.join();
    assert(claimed==1);
    // The production action uses the native order and balances all accumulated WillSleep(false).
    NVRMNVDAFramebuffer f;
    f.fWillSleepOff=3;
    f.fFamilyWake.advance(Wake::GpuStandby);
    f.fFamilyWake.advance(Wake::GpuResumed);
    assert(f.finish()==kIOReturnNotReady && f.calls.empty());
    f.fFamilyWake.advance(Wake::RootPoweredOn);
    f.fFamilyWake.advance(Wake::DisplayOff);
    assert(f.finish()==kIOReturnNotReady && f.calls.empty());
    f.fFamilyWake.advance(Wake::DisplayOn);
    f.fStopping=1;
    assert(f.finish()==kIOReturnNotReady && f.calls.empty());
    f.fStopping=0;
    assert(f.finish()==kIOReturnSuccess);
    assert((f.calls==std::vector<int>{1,2,3,3,3,4}));
    assert(f.fWillSleepOff==0 && !f.fFamilyWake.pending());
    assert(f.finish()==kIOReturnNotReady && f.calls.size()==6);
    // A wake the native family has already completed must not be delivered again.
    f.fFamilyWake.advance(Wake::GpuStandby);
    f.fFamilyWake.advance(Wake::GpuResumed);
    f.fFamilyWake.advance(Wake::RootPoweredOn);
    assert(f.finish()==kIOReturnSuccess && f.calls.size()==6);
    puts("PASS: readiness orders, dark wake, lost GPU, concurrent claims, stopped/stale action, native paging and notification order");
}
'''
with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d)
    source = d / 't.cpp'
    source.write_text(fixture + action + checks)
    subprocess.run(['clang++', '-std=c++17', '-pthread', '-Wall', '-I',
                    str(root / 'kexts/NVRMFB/fb'), str(source), '-o', str(d / 't')], check=True)
    subprocess.run([str(d / 't')], check=True)
