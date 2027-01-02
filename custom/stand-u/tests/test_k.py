"""test_k.py [quellbaum]: Warteblock aus NVResource::pageoff unveraendert uebersetzen und mit zwei Threads fahren.
Nachgebildet: Sperre, Fertigmeldung mit 100-ms-Grenze und ein Absender, der die Sperre braucht, bevor er fertig melden kann."""
import pathlib,re,subprocess,sys,tempfile
W=pathlib.Path(sys.argv[1] if len(sys.argv)>1 else pathlib.Path(__file__).resolve().parent/'src_neu5'); s=(W/'kexts/NVRM/accel/nvrm-accel.cpp').read_text()
f=s[s.index('void NVResource::pageoff('):]; f=f[:f.index('\n}\n')]
i=f.index('    struct NVHold {'); block=f[i:f.index('    IOMemoryDescriptor *md =',i)]
assert block.count('nvFamUnlock(a);')==block.count('nvFamLock(a, false);')==1
vor=re.search(r'static int gPoUnlocked = (\d);',s).group(1)
def lauf(block,vorgabe):
    c=r'''
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstdint>
#include <mutex>
#include <thread>
#include "nvaccel_lock_owner.h"
typedef long long SInt64; typedef std::chrono::steady_clock C;
struct OSObject{std::atomic<int> refs{1}; void retain(){refs++;} void release(){refs--;}};
static uint64_t mach_absolute_time(){return (uint64_t)C::now().time_since_epoch().count();}
static void absolutetime_to_nanoseconds(uint64_t a,uint64_t*n){*n=a;}
static void OSAddAtomic64(SInt64 v,SInt64*p){__atomic_add_fetch(p,v,__ATOMIC_SEQ_CST);}
static void *ich(){static thread_local char c; return &c;}
struct NVAccel:OSObject{std::mutex m; nvaccel_lock_owner o{}; bool mayRelease(){return nvaccel_owner_may_release(&o,ich());} static NVAccel*resolve(void*p){return (NVAccel*)p;}};
static std::atomic<int> freigaben{0};
static bool nvFamLock(NVAccel*a,bool){a->m.lock();nvaccel_owner_did_lock(&a->o,ich());return true;}
static void nvFamUnlock(NVAccel*a){freigaben++;nvaccel_owner_will_unlock(&a->o,ich());a->m.unlock();}
static std::mutex pm; static std::condition_variable pc; static bool offen; static int timeouts;
static bool nvSurfIsPending(unsigned){std::lock_guard<std::mutex> g(pm);return offen;}
enum{kSurfWaitPageoff,kSurfWaitPageoffLocked}; static void nvSurfWaitReady(unsigned,int=0){std::unique_lock<std::mutex> g(pm); if(!pc.wait_for(g,std::chrono::milliseconds(100),[]{return !offen;})){timeouts++;offen=false;}}
static unsigned _ZNK9IOSurface12getSurfaceIDEv(void*){return 147;}
struct NVVidMemory{int fRmHandle=1,fScanout=0;unsigned fBytes=4096;} gVm; struct H{int x;};
static std::atomic<bool> weg{false}; static int familie,kopie;
static bool nvAccelRmHandles(void*,H*){return true;}
#define NV_FAM_PAGEOFF(ev,a1,out,a3) ((void)(ev),(void)(a1),(void)(out),(void)(a3),familie++)
enum{kNvResCache=8,kNvResType=0};
static int gPoUnlocked=VORGABE; static SInt64 gCntPoUnlocked,gCntPoNotOwner; static int gPoUnlockedMaxUs;
struct NVResource:OSObject{ alignas(8) unsigned char raw[16]; void*fAccel; void pageoff(); } gR;
static NVVidMemory*nvres_vidmem(NVResource*){return weg?nullptr:&gVm;}
static void*gCache[3]={0,0,&gVm};
void NVResource::pageoff(){ volatile unsigned char*r=raw; void*cache=*(void*volatile*)(r+kNvResCache); NVVidMemory*vm=nvres_vidmem(this); H h; void*ev=0,*out=0; bool a1=false; int a3=0;
 void*surf=(r[kNvResType]==0xc0&&cache)?*(void*volatile*)((unsigned char*)cache+0x10):nullptr;
BLOCK
 (void)vm;(void)h;kopie++; }
struct E{double ms;int to,frei,fam,kop;long long un,no;};
static E fahr(bool doppelt,bool entzogen){ NVAccel a; gR.fAccel=&a; gR.raw[0]=0xc0; *(void**)(gR.raw+8)=gCache; gR.refs=1; offen=true;timeouts=0;freigaben=0;familie=kopie=0;gCntPoUnlocked=gCntPoNotOwner=0;weg=false;
 a.m.lock(); nvaccel_owner_did_lock(&a.o,ich()); if(doppelt)nvaccel_owner_did_lock(&a.o,ich());
 std::thread t([&]{ a.m.lock(); if(entzogen)weg=true; a.m.unlock(); std::this_thread::sleep_for(std::chrono::milliseconds(3)); std::lock_guard<std::mutex> g(pm); offen=false; pc.notify_all(); });
 auto t0=C::now(); gR.pageoff(); double ms=std::chrono::duration<double,std::milli>(C::now()-t0).count();
 if(!nvaccel_owner_may_release(&a.o,ich())&&!doppelt)printf("SPERRE NICHT ZURUECK ");
 if(a.m.try_lock()){printf("SPERRE FREI ");} a.m.unlock(); t.join(); if(gR.refs!=1||a.refs!=1)printf("REFERENZ OFFEN ");
 return {ms,timeouts,freigaben,familie,kopie,gCntPoUnlocked,gCntPoNotOwner}; }
int main(){ auto z=[](const char*n,E e){printf("%s ms=%d to=%d frei=%d fam=%d kop=%d un=%lld no=%lld\n",n,(int)e.ms,e.to,e.frei,e.fam,e.kop,e.un,e.no);};
 z("vorgabe",fahr(false,false)); z("doppelt",fahr(true,false)); z("entzogen",fahr(false,true)); gPoUnlocked=0; z("aus",fahr(false,false)); }
'''.replace('BLOCK',block).replace('VORGABE',vorgabe)
    with tempfile.TemporaryDirectory() as t:
        t=pathlib.Path(t); (t/'t.cpp').write_text(c)
        subprocess.run(['xcrun','clang++','-std=c++17','-g','-fsanitize=thread,undefined','-fno-sanitize-recover=all','-I',str(W/'kexts/NVRM/accel'),str(t/'t.cpp'),'-o',str(t/'t')],check=True)
        r=subprocess.run([str(t/'t')],capture_output=True,text=True,timeout=60); return r
def werte(r): return {z.split()[0]:dict(x.split('=') for x in z.split()[1:]) for z in r.stdout.splitlines() if z.split()[1].startswith('ms=')}
r=lauf(block,vor); print(r.stdout,end=''); assert r.returncode==0,r.stderr[-1500:]
assert 'SPERRE' not in r.stdout and 'REFERENZ' not in r.stdout; w=werte(r)
assert int(w['vorgabe']['ms'])<50 and w['vorgabe']['to']=='0' and w['vorgabe']['un']=='1' and w['vorgabe']['kop']=='1'; print('ok: Vorgabe gibt die Sperre frei, der Absender wird fertig, kein Abbruch')
assert int(w['aus']['ms'])>=99 and w['aus']['to']=='1' and w['aus']['frei']=='0'; print('ok: Gegenprobe Schalter 0 = bisheriges Verhalten, zirkulaeres Warten endet erst nach 100 ms')
assert w['doppelt']['frei']=='0' and w['doppelt']['no']=='1'; print('ok: doppelt gehaltene Sperre wird nicht freigegeben')
assert w['entzogen']['fam']=='1' and w['entzogen']['kop']=='0'; print('ok: waehrend des Wartens entzogener Speicher wird nicht kopiert')
print('Alle Pruefungen zu K bestanden')
