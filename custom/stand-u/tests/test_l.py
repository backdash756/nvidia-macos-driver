"""test_l.py [quellbaum]: echtes vramRelease, echte Zuteilungs- und Lochtabelle, echte Sperrklasse und der echte Halter aus flipToMemory.
freeMemory dauert hier 30 ms. Gegenproben veraendern den Quelltext und muessen scheitern."""
import pathlib,subprocess,sys,tempfile
W=pathlib.Path(sys.argv[1]) if len(sys.argv)>1 else pathlib.Path(__file__).resolve().parent/'src_neu6'; FB=W/'kexts/NVRMFB/fb'
S=(FB/'nvrm-fb.cpp').read_text(); K='NVRMNVDAFramebuffer::'
T=r'''
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <mutex>
#include <thread>
using SInt64=long long; using UInt64=unsigned long long;
#include "nvrm-allocation-table.h"
#include "nvrm-vram-holes.h"
#define P(x) do{if(!(x)){printf("FEHLER Zeile %d: %s\n",__LINE__,#x);fflush(stdout);_Exit(1);}}while(0)
static uint64_t mach_absolute_time(){return std::chrono::steady_clock::now().time_since_epoch().count();}
static void absolutetime_to_nanoseconds(uint64_t t,uint64_t*n){*n=t;}
template<class A,class B> static long long OSAddAtomic64(A v,B*p){return __atomic_fetch_add(p,(long long)v,__ATOMIC_SEQ_CST);}
struct IORecursiveLock{std::recursive_mutex m;}; static IORecursiveLock gGate; static IORecursiveLock*startLock(){return &gGate;}
static thread_local int tief; static void IORecursiveLockLock(IORecursiveLock*l){l->m.lock();tief++;} static void IORecursiveLockUnlock(IORecursiveLock*l){tief--;l->m.unlock();}
#define nmFlicker(...) ((void)0)
static bool nmFlickerEnabled(){return false;}
enum NVRMDisplayGatePath:uint32_t{kDisplayGateOther,kDisplayGateFlip,kDisplayGateCursor,kDisplayGateCursorImage,kDisplayGateVramGrant,kDisplayGateVramRelease,kDisplayGatePaths};
static volatile SInt64 gGatePasses[kDisplayGatePaths],gGateWaitNs[kDisplayGatePaths],gGateHeldNs[kDisplayGatePaths],gGateWaitMaxNs[kDisplayGatePaths],gGateHeldMaxNs[kDisplayGatePaths],gGateFreeNs,gGateFreeMaxNs;
static void nvrmStatMax(volatile SInt64*m,SInt64 v){SInt64 a=__atomic_load_n(m,__ATOMIC_SEQ_CST);while(v>a&&!__atomic_compare_exchange_n(m,&a,v,false,__ATOMIC_SEQ_CST,__ATOMIC_SEQ_CST));}
static void nvrmStatSince(uint64_t s,volatile SInt64*a,volatile SInt64*b){SInt64 n=mach_absolute_time()-s;OSAddAtomic64(n,a);nvrmStatMax(b,n);}
KLASSE
enum{NVKMS_KAPI_MAPPING_TYPE_KERNEL}; struct NvKmsKapiMemory{std::atomic<int> frei{0};}; struct NvKmsKapiDevice{};
static std::atomic<bool> gBusy{false}; static std::atomic<int> gMitSperre{0}; struct FBx; static std::atomic<int> *gRefs; static std::atomic<int> gRefsBeimFreigeben{0};
struct NvKmsKapiFunctionsTable{ void unmapMemory(NvKmsKapiDevice*,NvKmsKapiMemory*,int,void*){} void destroySurface(...){}
 void freeMemory(NvKmsKapiDevice*,NvKmsKapiMemory*m){ if(tief)gMitSperre++; if(gRefs)gRefsBeimFreigeben=gRefs->load(); gBusy=true; std::this_thread::sleep_for(std::chrono::milliseconds(30)); m->frei++; gBusy=false; } };
struct NVRMVramRequest{void*handle,*kva;unsigned long long phys,actualSize,allocationCookie;};
static NVRMAllocationTable<NvKmsKapiMemory,4096> gAllocations; static NvrmHoleTable gVramHoles; static volatile SInt64 gVramMappedBytes,gCntRelease,gCntReleaseBytes;
static std::atomic<int> gEpoche{0}; static void advanceFlipEpoch(){gEpoche++;}
struct FBx; struct NVRMCallReference{FBx*o;explicit NVRMCallReference(FBx*x):o(x){}~NVRMCallReference();};
struct NVFlipEntry{NvKmsKapiMemory*pin;};
struct FBx{ NvKmsKapiFunctionsTable*fKms; NvKmsKapiDevice*fDev; unsigned fHead=0; unsigned long long fBar1Base=0x1000; std::atomic<int> refs{1}; void retain(){refs++;} void release(){refs--;}
 bool vramRelease(NVRMVramRequest*r);
 void verdraengen(NVFlipEntry&entry,bool frueh){
HALTER
   NVRMDisplayGate gate(kDisplayGateFlip,fHead); if(frueh)return;
EINTRAG
   entry={}; P(tief==1); } };
NVRMCallReference::~NVRMCallReference(){o->release();}
FREIGABE
static double ms(uint64_t a){return (mach_absolute_time()-a)/1e6;}
static double zeiger(){uint64_t t=mach_absolute_time();{NVRMDisplayGate c(kDisplayGateCursor,1);}return ms(t);}
int main(){ NvKmsKapiFunctionsTable k; NvKmsKapiDevice d; FBx f; f.fKms=&k; f.fDev=&d; gRefs=&f.refs; static NvKmsKapiMemory m,m2,pin; int kva;
 unsigned long long c=gAllocations.insert(&m,65536,0x2000); nvrmHolesAdd(&gVramHoles,0x1000,65536); gVramMappedBytes=65536;
 NVRMVramRequest r{&m,&kva,0x2000,65536,c},r2=r; bool a=false,b=true;
 std::thread t([&]{a=f.vramRelease(&r);}); while(!gBusy)std::this_thread::yield();
 double z=zeiger(); P(z<10); P(gEpoche==1); puts("ok: Mauszeiger kommt waehrend der Freigabe durch");
 b=f.vramRelease(&r2); P(!b); P(gVramMappedBytes==65536&&gVramHoles.n==1); puts("ok: zweite Freigabe derselben Flaeche wird abgelehnt, Budget zaehlt sie bis zum Ende");
 // dieselbe BAR1-Adresse wird vergeben, bevor die Freigabe fertig gebucht ist
 {NVRMDisplayGate g(kDisplayGateVramGrant);P(gAllocations.insert(&m2,65536,0x2000));nvrmHolesAdd(&gVramHoles,0x1000,65536);OSAddAtomic64(65536,&gVramMappedBytes);}
 t.join(); P(a&&m.frei==1&&gMitSperre==0&&f.refs==1&&gRefsBeimFreigeben==2); P(gVramHoles.n==1&&gVramHoles.off[0]==0x1000&&gVramMappedBytes==65536&&gCntRelease==1&&!r.handle&&!r.allocationCookie);
 puts("ok: einmal freigegeben, Loch- und Budgetbuchung stimmen auch bei Wiedervergabe der Adresse");
 P(gGateFreeMaxNs>=29000000&&gGateHeldMaxNs[kDisplayGateVramRelease]<10000000); puts("ok: Zaehler trennt freie und gesperrte Zeit");
 NVFlipEntry e{&pin}; std::thread w([&]{f.verdraengen(e,false);}); while(!gBusy)std::this_thread::yield(); z=zeiger(); P(z<10); w.join(); P(pin.frei==1&&!e.pin&&gMitSperre==0&&f.refs==1); puts("ok: verdraengter Cache-Eintrag wird nach der Sperre freigegeben, genau einmal");
 NVFlipEntry e2{&pin}; f.verdraengen(e2,true); P(pin.frei==1&&f.refs==1); puts("ok: ohne Verdraengung wird nichts freigegeben");
 {std::atomic<bool> halt{false}; std::thread x([&]{while(!halt){NVRMDisplayGate g(kDisplayGateCursor);}}); std::thread v[4]; static NvKmsKapiMemory q[4]; NVRMVramRequest y[4]; {NVRMDisplayGate g; for(int i=0;i<4;i++){y[i]={&q[i],&kva,0x100000ull*(i+1),4096,gAllocations.insert(&q[i],4096)};nvrmHolesAdd(&gVramHoles,y[i].phys-0x1000,4096);OSAddAtomic64(4096,&gVramMappedBytes);}}
  for(int i=0;i<4;i++)v[i]=std::thread([&,i]{if(!f.vramRelease(&y[i]))_Exit(1);}); for(auto&i:v)i.join(); halt=true; x.join(); P(gVramHoles.n==1&&gVramMappedBytes==65536); for(auto&i:q)P(i.frei==1); puts("ok: vier gleichzeitige Freigaben");}
 puts("bestanden"); }
'''
def teil(s,a,e,ab=0): i=s.index(a,ab); return s[i:s.index(e,i)+len(e)]
def lauf(s,san=()):
    ff=s.index('bool '+K+'flipToMemory('); kopf=s[s.index('{\n',ff)+2:s.index('    const bool landed',ff)]
    evi=s.index('fKms->destroySurface(fDev, entry.surf);',ff); ein=s[evi+len('fKms->destroySurface(fDev, entry.surf);'):s.index('entry = {};',evi)]
    q=T.replace('KLASSE',teil(s,'class NVRMDisplayGate {','\n};\n')).replace('HALTER',kopf).replace('EINTRAG',ein).replace('FREIGABE',teil(s,'bool '+K+'vramRelease(','\n}\n').replace(K,'FBx::').replace('(struct NvKmsKapiMemory *)','(NvKmsKapiMemory *)'))
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d)/'t.cpp'; p.write_text(q); b=subprocess.run(['c++','-std=c++17','-O1','-g','-w',*san,'-I',str(FB),str(p),'-o',d+'/t'],capture_output=True,text=True); assert not b.returncode,b.stderr[:2500]
        try: return subprocess.run([d+'/t'],capture_output=True,text=True,timeout=30)
        except subprocess.TimeoutExpired: return subprocess.CompletedProcess([],1,'FEHLER Zeitueberschreitung','')
r=lauf(S); print(r.stdout.strip()); assert r.returncode==0 and 'bestanden' in r.stdout,r.stderr[:1500]
def neg(n,*p):
    s=S
    for a,b in p: assert s.count(a)==1,(n,s.count(a)); s=s.replace(a,b)
    r=lauf(s); assert r.returncode,'Gegenprobe unerkannt: '+n; print('Gegenprobe erkannt:',n,'|',next((z for z in r.stdout.splitlines() if 'FEHLER' in z),'Absturz')[:100])
neg('Freigabe in der Sperre (bisher)',('    gate.leave();\n    const uint64_t free0','    const uint64_t free0'),('&gGateFreeMaxNs);\n    gate.enter();\n','&gGateFreeMaxNs);\n'))
neg('danach nicht wieder gesperrt',('&gGateFreeMaxNs);\n    gate.enter();\n','&gGateFreeMaxNs);\n'),('    if (fBar1Base && r->phys >= fBar1Base && r->actualSize) nvrm','    P(tief==1); if (fBar1Base && r->phys >= fBar1Base && r->actualSize) nvrm'))
neg('Eintrag erst nach der Freigabe entfernt',('    if (!gAllocations.remove(mem, r->allocationCookie)) return false;\n','    if (!gAllocations.size(mem, r->allocationCookie)) return false;\n'))
neg('keine Referenz waehrend der Freigabe',('    retain(); NVRMCallReference self(this);   // stop() gets the gate while the memory goes back outside it\n',''))
neg('Cache-Eintrag in der Sperre freigegeben',('            evicted.kms = fKms; evicted.dev = fDev; evicted.pin = entry.pin;\n','            if (entry.pin) fKms->freeMemory(fDev, entry.pin);\n'))
neg('Cache-Eintrag nie freigegeben',(' evicted.pin = entry.pin;\n','\n'))
for san in ('address,undefined','thread'):
    r=lauf(S,('-fsanitize='+san,)); assert r.returncode==0 and not r.stderr.strip(),(r.stdout[-300:],r.stderr[:1800]); print('mit Sanitizer',san+': bestanden')
print('Alle Pruefungen zu L bestanden')
