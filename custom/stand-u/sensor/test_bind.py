#!/usr/bin/env python3
"""test_bind.py <NVRM> <NVRM_PREV>: run the kext's own binding code against both real driver images on the host.
Needs the generated headers (kext/build.sh). Mutations of the source must be caught."""
import pathlib, re, subprocess, sys, tempfile
W = pathlib.Path(__file__).resolve().parent.parent
NEU, ALT = sys.argv[1:3]
src = (W / 'kext/SMCNvidiaGPU.cpp').read_text()


def teil(a, b, s):
    i = s.index(a)
    return s[i:s.index(b, i)]


def syms(b):
    t = {}
    for l in subprocess.check_output(['nm', b], text=True).splitlines():
        p = l.split()
        if len(p) == 3 and p[1] in 'Tt':
            t[p[2]] = p[0]
    return ','.join('0x' + t[n] for n in ('_gpumgrGetGpu', '_gpuCreateRusdMemory_IMPL', '_gpuRusdInitPhysical_KERNEL',
        '_rmapiLockAcquire', '_rmapiLockRelease', '_nv_xnu_pm_enter', '_nv_xnu_pm_exit', '_rmapiLockIsOwner',
        '_rmDeviceGpuLockIsOwner', '_rmGpuGroupLockAcquire', '_rmGpuGroupLockRelease', '_gpuIsGpuFullPower_IMPL',
        '_rpcRmApiControl_GSP', '_nv_xnu_phys_for_kernel_va'))


KOPF = r'''
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <cstdarg>
#include <cstdlib>
#include <fcntl.h>
#include <unistd.h>
#include <sys/mman.h>
#include <sys/stat.h>
typedef uint64_t UInt64; typedef uint32_t UInt32; typedef uint8_t UInt8;
#define RMSG_LOCK_WRITE 0x0u
#define RMSG_MODULE_WORKITEM 0x100u
static int nvgpulockerr, nvgpuownererr, nvgpurpc, nvgpurpcskip, nvgpurpcerr, nvgpulayout, nvgpuforced;
static char nvgpulayoutsrc[48], nvgpudiscover[160], nvgpustate[192];
#define SMCNVG_LOG(...) ((void)0)
#include "nvrm_bindings.h"
#include "nvrm_bindings_prev.h"
#include "nvrm_bindings_legacy.h"
'''
MITTE = r'''
static bool gNvrmBaseKnown; static int gNvrmAuto = 1, nvgpufForceArg = 0; static bool gRuntimeTried = true;
static char gRuntimePath[8]; static int laufzeit;
static bool nvrm_locate_driver() { return gNvrmAnchor != 0; }
static bool nvrm_bind_runtime() { laufzeit++; return false; }
'''
MAIN = r'''
static unsigned char *lade(const char *p) {
    int fd = open(p, O_RDONLY); struct stat s; fstat(fd, &s);
    auto *m = (unsigned char *)mmap(nullptr, s.st_size, PROT_READ | PROT_WRITE, MAP_PRIVATE, fd, 0); close(fd);
    if (m == MAP_FAILED) exit(9); return m;
}
static void null() { gApi = {}; gLocks = {}; gRpcOff = gNvrmBase = 0; laufzeit = 0; nvgpulayoutsrc[0] = 0; }
#define MUSS(x) do { if (!(x)) { printf("FEHLER Zeile %d: %s\n", __LINE__, #x); exit(1); } } while (0)
static void gebunden(unsigned char *m, const UInt64 *o, const char *quelle) {
    null(); gNvrmAnchor = (UInt64)m + o[13]; MUSS(nvrm_bind());
    const void *hat[] = {(void*)gApi.gpu, (void*)gApi.createRusd, (void*)gApi.linkRusd, (void*)gApi.lock, (void*)gApi.unlock,
        (void*)gApi.pmEnter, (void*)gApi.pmExit, (void*)gLocks.apiOwner, (void*)gLocks.owner, (void*)gLocks.acquire,
        (void*)gLocks.release, (void*)gLocks.powered, (void*)(gNvrmBase + gRpcOff)};
    for (int i = 0; i < 13; i++) MUSS(hat[i] == (void *)(m + o[i]));
    MUSS(!strncmp(nvgpulayoutsrc, quelle, strlen(quelle))); MUSS(!laufzeit);
}
static int rufe; static unsigned char frei;
static unsigned fakeControl(void *, UInt32 c, UInt32 s, UInt32 cmd, void *, UInt32) { rufe++; return c == 7 && s == 9 && cmd == 5 ? 0 : 3; }
static unsigned fremd(void *, UInt32, UInt32, UInt32, void *, UInt32) { rufe += 100; return 0; }
static unsigned char gpuObj[0x8000];
static void abfrage() {
    // Echte sensorRpc mit nachgebildeten Sperren: nur das gebundene Ziel darf gerufen werden.
    MUSS(gRpcOff);
    gApi.gpu = [](unsigned) -> void * { return gpuObj; }; gApi.lock = [](unsigned, unsigned) { return 0; };
    gApi.unlock = [] {}; gApi.pmEnter = [] { return 0; }; gApi.pmExit = [](int) {};
    gLocks.apiOwner = []() -> unsigned char { return 0; }; gLocks.owner = [](unsigned) -> unsigned char { return frei; };
    gLocks.acquire = [](unsigned, int, unsigned, unsigned, unsigned *m) -> unsigned { frei = 1; *m = 1; return 0; };
    gLocks.release = [](unsigned, unsigned) { frei = 0; }; gLocks.powered = [](void *) -> unsigned char { return 1; };
    memcpy(gpuObj + gOffClient, "\7\0\0\0", 4); memcpy(gpuObj + gOffSubdevice, "\11\0\0\0", 4);
    UInt64 f = (UInt64)&fakeControl; memcpy(gpuObj + gOffRmapiControl, &f, 8); gNvrmBase = f - gRpcOff;
    rufe = nvgpurpc = nvgpurpcskip = nvgpurpcerr = 0;
    MUSS(sensorRpc(gpuObj, 5, nullptr, 0) == 0 && rufe == 1 && nvgpurpc == 1 && !nvgpurpcskip && !frei);
    f = (UInt64)&fremd; memcpy(gpuObj + gOffRmapiControl, &f, 8);
    MUSS(sensorRpc(gpuObj, 5, nullptr, 0) == -1 && rufe == 1 && nvgpurpcskip == 1 && !frei);
    gRpcOff = 0; gNvrmBase = f; MUSS(sensorRpc(gpuObj, 5, nullptr, 0) == -1 && rufe == 1);
}
int main(int, char **v) {
    const UInt64 neu[] = {NEUSYM}, alt[] = {ALTSYM};
    auto *n = lade(v[1]), *a = lade(v[2]);
    gebunden(n, neu, "current:"); abfrage(); gebunden(a, alt, "previous:"); abfrage();
    // Jede einzelne veraenderte Stelle muss die Bindung verhindern; die Platten-Fassung bekommt nie Sperrfunktionen.
    for (int k = 0; k < 2; k++) for (int i = 0; i < 14; i++) {
        auto *m = k ? a : n; const UInt64 *o = k ? alt : neu;
        m[o[i] + 9] ^= 0x5a; null(); gNvrmAnchor = (UInt64)m + o[13];
        MUSS(!nvrm_bind() && !gLocks.apiOwner && !gRpcOff); m[o[i] + 9] ^= 0x5a;
        gebunden(m, o, k ? "previous:" : "current:");
    }
    puts("ok");
}
'''


def baue(s, d, n):
    code = KOPF + teil('struct NvrmApi {', 'static inline UInt64 nvsens_now_ns', s).replace('#include "gpu_control.hpp"', (W / 'kext/gpu_control.hpp').read_text().replace('#pragma once', '')) \
        + 'static void nvsens_state_set(const char *, ...) {}\n' + teil('static bool sig_matches(', 'static bool nvrm_apply_table(', s) \
        + teil('static bool nvrm_apply_table(', 'static void nvrm_uuid_bytes', s)
    code += MITTE + teil('static UInt64 nvrm_anchor_for(', '/* ---- binding from the driver', s) \
        + teil('/* 1 bound, 0 another build', '/* Run one RM operation', s) + teil('static int sensorRpc(', '/* PCIe generation', s) \
        + MAIN.replace('NEUSYM', syms(NEU)).replace('ALTSYM', syms(ALT))
    c = d / f't{n}.cpp'
    c.write_text(code)
    r = subprocess.run(['clang++', '-std=c++17', '-O1', '-fsanitize=address,undefined', '-Wno-everything', '-I', W / 'kext', c, '-o', d / f't{n}'], capture_output=True, text=True)
    if r.returncode:
        return 'BAU ' + r.stderr[:1500]
    r = subprocess.run([d / f't{n}', NEU, ALT], capture_output=True, text=True)
    return 'ok' if r.returncode == 0 and r.stdout == 'ok\n' else 'FEHLER ' + (r.stdout + r.stderr)[:300]


MUT = [('const NvrmTable &t = k ? kPreviousTable : kCurrentTable;', 'const NvrmTable &t = kCurrentTable;'),
       ('k ? kPreviousLocks : kCurrentLocks', 'kCurrentLocks'), ('gRpcOff = l.rpc;', 'gRpcOff = NVRM_OFF_rpc;'),
       (' || control != gNvrmBase + gRpcOff', ''), ('!gRpcOff || ', ''), ('gLocks = locks;', ''),
       ('!sig_matches(gNvrmBase + l.rpc, l.sigRpc)', 'false'), ('!sig_matches(gNvrmBase + l.powered, l.sigPowered)', 'false'),
       ('gNvrmBase + l.release)', 'gNvrmBase + l.acquire)')]
with tempfile.TemporaryDirectory() as t:
    d = pathlib.Path(t)
    e = baue(src, d, 0)
    if e != 'ok':
        sys.exit(e)
    for i, (a, b) in enumerate(MUT, 1):
        assert src.count(a) == 1, (a, src.count(a))
        e = baue(src.replace(a, b), d, i)
        if not e.startswith('FEHLER'):
            sys.exit(f'Gegenprobe {i} nicht erkannt: {a} -> {e}')
print(f'Bindung an beide NVRM-Staende: bestanden, {len(MUT)} Gegenproben erkannt')
