"""I und J mit den echten Funktionen aus dem Quelltext, echten Threads und einer echten rekursiven Sperre.
test_ij.py [quellbaum]   Ohne Angabe src_neu4. Gegenproben veraendern den Quelltext und muessen scheitern."""
import pathlib,subprocess,sys,tempfile
H=pathlib.Path(__file__).resolve().parent; W=pathlib.Path(sys.argv[1]) if len(sys.argv)>1 else H/'src_neu4'
S=(W/'kexts/NVRMFB/fb/nvrm-fb.cpp').read_text(); K='NVRMNVDAFramebuffer::'
def heb(s,a):
    i=s.index(a); j=s.index('\n}\n',i)+3; return s[i:j]
def klasse(s): i=s.index('class NVRMDisplayGate {'); return s[i:s.index('\n};\n',i)+4]
def flipkopf(s):
    i=s.index('bool '+K+'flipToMemory('); i=s.index('{\n',i)+2; return s[i:s.index('    if (copied',i)]
def nullen(s):
    i=s.index('    const uint64_t zero0'); a=s.rfind('    gate.leave();',0,i); a=a if a>=0 and i-a<80 else i
    return s[a:s.index('    const UInt64 allocationCookie',i)]
T=r'''
#include <atomic>
#include <cassert>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <thread>
using NvU64=unsigned long long; using NvBool=int; using SInt32=int; using UInt64=unsigned long long; using SInt64=long long; using NvU32=uint32_t;
#undef assert
#define assert(x) do { if(!(x)) { printf("FEHLER Zeile %d: %s\n",__LINE__,#x); fflush(stdout); _Exit(1); } } while(0)
enum { NV_TRUE=1,NV_FALSE=0,NVKMS_KAPI_LAYER_PRIMARY_IDX=0,kMicrosecondScale=1000,kMillisecondScale=1000000,THREAD_UNINT=0 };
enum { NM_LATCH,NM_DISPLAY_GATE };
#define nmFlicker(...) ((void)0)
#define FBLOG(...) ((void)0)
static bool nmFlickerEnabled(){return false;}
static uint64_t mach_absolute_time(){return std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now().time_since_epoch()).count();}
static void absolutetime_to_nanoseconds(uint64_t t,uint64_t*n){*n=t;}
static void clock_interval_to_deadline(uint32_t v,uint32_t s,uint64_t*o){*o=mach_absolute_time()+(uint64_t)v*s;}
static void IOSleep(unsigned ms){std::this_thread::sleep_for(std::chrono::milliseconds(ms));}
template<class A,class B> static long long OSAddAtomic64(A v,B*p){return __atomic_fetch_add(p,(long long)v,__ATOMIC_SEQ_CST);}
static SInt32 OSAddAtomic(int v,volatile SInt32*p){return __atomic_fetch_add(p,v,__ATOMIC_SEQ_CST);}
struct IORecursiveLock{std::recursive_mutex m;std::atomic<std::thread::id> wem;int tief=0;};
static IORecursiveLock gGate; static IORecursiveLock*startLock(){return &gGate;}
static void IORecursiveLockLock(IORecursiveLock*l){l->m.lock();l->wem=std::this_thread::get_id();l->tief++;}
static void IORecursiveLockUnlock(IORecursiveLock*l){if(--l->tief==0)l->wem=std::thread::id();l->m.unlock();}
static bool IORecursiveLockHaveLock(IORecursiveLock*l){return l->wem==std::this_thread::get_id();}
#define HALTE_ICH() IORecursiveLockHaveLock(&gGate)
struct IOLock{std::mutex m;std::condition_variable_any c;}; using event_t=void*;
static IOLock*IOLockAlloc(){return new IOLock;} static void IOLockFree(IOLock*l){delete l;}
static bool OSCompareAndSwapPtr(void*o,void*n,void*volatile*p){return __sync_bool_compare_and_swap(p,o,n);}
static void IOLockLock(IOLock*l){l->m.lock();} static void IOLockUnlock(IOLock*l){l->m.unlock();}
static std::atomic<int> gSchlafMitSperre{0}, gSchlaf{0};
static int IOLockSleepDeadline(IOLock*l,event_t,uint64_t d,int){gSchlaf++; if(HALTE_ICH())gSchlafMitSperre++; uint64_t n=mach_absolute_time(); if(d>n)l->c.wait_for(l->m,std::chrono::nanoseconds(d-n)); return 0;}
static IOLock*volatile sFlipWaitLock; static volatile SInt32 sFlipWakeEv[8];
enum NVRMDisplayGatePath:uint32_t{kDisplayGateOther,kDisplayGateFlip,kDisplayGateCursor,kDisplayGateCursorImage,kDisplayGateVramGrant,kDisplayGateVramRelease,kDisplayGatePaths};
static volatile SInt64 gGatePasses[kDisplayGatePaths],gGateWaitNs[kDisplayGatePaths],gGateHeldNs[kDisplayGatePaths],gGateWaitMaxNs[kDisplayGatePaths],gGateHeldMaxNs[kDisplayGatePaths];
static volatile SInt64 gGatePriorNs,gGatePriorMaxNs,gGateZeroNs,gGateZeroMaxNs,gPriorFreeNs,gPriorFreeMaxNs;
static void nvrmStatMax(volatile SInt64*m,SInt64 v){if(v>*m)*m=v;}
static void nvrmStatSince(uint64_t s,volatile SInt64*a,volatile SInt64*b){SInt64 n=mach_absolute_time()-s;OSAddAtomic64(n,a);nvrmStatMax(b,n);}
KLASSE
static std::atomic<int> gOhneSperre{0};
struct NvKmsKapiMemory{}; struct NvKmsKapiDevice{}; struct NvKmsKapiFunctionsTable{void freeMemory(...){}}; static volatile SInt64 gGateFreeNs,gGateFreeMaxNs;
struct Kms{ std::atomic<uint64_t> landet{0}; std::atomic<bool> fehler{false};
 NvBool getFlipPendingStatus(void*,unsigned,int,NvBool*p){ if(!HALTE_ICH())gOhneSperre++; if(fehler)return 0; *p=mach_absolute_time()<landet; return 1; }
 void unmapMemory(...){} void freeMemory(...){} };
static const uint64_t kFlipStuckUs=100000;
struct NMFlickerLink{uint64_t sequence;};
struct FB; struct NVRMCallReference{FB*o;explicit NVRMCallReference(FB*x):o(x){}~NVRMCallReference();};
struct FB{ Kms*fKms; void*fDev=this; unsigned fHead=0; bool fSubmissionFaulted=false,fSubmissionSeen=true,fFaultDark=false,fPriorAwaited=false; volatile SInt32 fStopping=0;
 uint64_t fFlipSubmitAbs=mach_absolute_time(),fTracePending=0; void*fTracePendingSurface=nullptr; std::atomic<int> refs{1}, minRefsNachWarten{99}; uint64_t periode=16667;
 enum{kPriorDone=0,kPriorLate=1,kPriorStuck=2};
 void retain(){refs++;} void release(){refs--;}
 uint64_t flipWaitUs(){assert(HALTE_ICH()); return periode+periode/4;}
 bool recoverSubmission(){return true;}
 bool waitFlipDone(uint64_t); int priorFlipState(); bool awaitPriorFlip(); bool grant(void*,size_t);
 // flipToMemory: echter Anfang, danach die Abfrage aus submitConfig
 int flip(){ const NMFlickerLink*link=nullptr; auto innen=[&]()->bool{
FLIPKOPF
   int r=refs; if(r<minRefsNachWarten)minRefsNachWarten=r;
   ergebnis=priorFlipState(); return true; };
   ergebnis=-1; innen(); return ergebnis; } int ergebnis=-1; };
NVRMCallReference::~NVRMCallReference(){o->release();}
FUNKTIONEN
static std::atomic<bool> gNullt{false}; static std::atomic<int> gNulltMitSperre{0}; static void*gErwartet; static bool gTot=false;
static void nvu_zero_wide(void*p,size_t n){gNullt=true; if(HALTE_ICH())gNulltMitSperre++; std::this_thread::sleep_for(std::chrono::milliseconds(30)); memset(p,0,n); gNullt=false;}
static volatile SInt64 gVramMappedBytes; enum{NVKMS_KAPI_MAPPING_TYPE_KERNEL}; static bool gEinfuegenOhne=false;
bool FB::grant(void*kva,size_t want){ NVRMDisplayGate gate(kDisplayGateVramGrant,fHead); void*mem=kva; (void)mem; if(gTot) {}
NULLEN
   if(!HALTE_ICH())gEinfuegenOhne=true; return true; }
static uint64_t jetzt(){return mach_absolute_time();} static double ms(uint64_t a){return (jetzt()-a)/1e6;}
int main(){
 setvbuf(stdout,nullptr,_IONBF,0);
 {Kms k;FB f;f.fKms=&k;uint64_t t=jetzt();assert(f.flip()==0&&ms(t)<10&&gSchlaf==0);puts("ok: voriger Flip fertig -> kein Warten");}
 {Kms k;FB a;a.fKms=&k;k.landet=jetzt()+15000000; std::atomic<int> erg{-1}; std::thread w([&]{erg=a.flip();});
  std::this_thread::sleep_for(std::chrono::milliseconds(2)); uint64_t laengste=0;int n=0; while(jetzt()+1000000<k.landet){uint64_t t=jetzt();{NVRMDisplayGate c(kDisplayGateCursor,1);}t=jetzt()-t;if(t>laengste)laengste=t;n++;IOSleep(1);}
  w.join(); printf("ok? Cursor kam waehrend des Wartens %d-mal durch, laengste Wartezeit %.2f ms\n",n,laengste/1e6); assert(erg==0&&gSchlaf>0&&gSchlafMitSperre==0&&n>=4&&laengste<5000000); assert(a.refs==1&&a.minRefsNachWarten==2); puts("ok: Sperre frei, Referenz bis zum Ende gehalten");}
 {Kms k;FB f;f.fKms=&k;f.periode=8000;k.landet=jetzt()+1000000000ull;uint64_t t=jetzt();assert(f.flip()==FB::kPriorLate);double m=ms(t);assert(m>=9.9&&m<16);assert(!f.fPriorAwaited);
  t=jetzt();IORecursiveLockLock(&gGate);int p=f.priorFlipState();IORecursiveLockUnlock(&gGate);m=ms(t);assert(p==FB::kPriorLate&&m>=9.9&&m<16);puts("ok: verspaeteter Flip wartet einmal 1,25 Perioden, der naechste Aufrufer wieder voll");}
 {Kms k;FB f;f.fKms=&k;f.periode=1000;f.fFlipSubmitAbs=jetzt()-150000000ull;k.landet=jetzt()+1000000000ull;assert(f.flip()==FB::kPriorStuck);puts("ok: haengender Flip wird weiter erkannt");}
 {Kms k;FB f;f.fKms=&k;k.landet=jetzt()+10000000;gSchlafMitSperre=0;IORecursiveLockLock(&gGate);assert(f.flip()==0);IORecursiveLockUnlock(&gGate);assert(gSchlafMitSperre>0);gSchlafMitSperre=0;puts("ok: wer die Sperre schon haelt, wartet wie bisher");}
 {Kms k;FB f;f.fKms=&k;f.periode=100000;k.landet=jetzt()+1000000000ull;uint64_t t=jetzt();std::thread w([&]{f.flip();});IOSleep(10);{NVRMDisplayGate g;f.fStopping=1;}w.join();assert(ms(t)<60&&f.ergebnis==-1&&f.refs==1);puts("ok: stop() waehrend des Wartens -> kein Flip mehr");}
 {Kms k;FB f;f.fKms=&k;k.fehler=true;uint64_t t=jetzt();assert(f.flip()==FB::kPriorLate&&ms(t)<10);puts("ok: Statusabfrage scheitert -> sofort wie bisher");}
 {Kms k;FB f;f.fKms=&k;f.fSubmissionSeen=false;k.landet=jetzt()+1000000000ull;uint64_t t=jetzt();assert(f.flip()==0&&ms(t)<10);}
 {Kms k;FB a,b;a.fKms=b.fKms=&k;Kms k2;b.fKms=&k2;b.fHead=1;k.landet=jetzt()+40000000;a.periode=33000;std::thread w([&]{a.flip();});IOSleep(3);uint64_t t=jetzt();assert(b.flip()==0);assert(ms(t)<20);w.join();puts("ok: ein langsames Display haelt das andere nicht auf");}
 assert(gOhneSperre==0);puts("ok: NVKMS-Status immer unter der Sperre gelesen");
 {FB f;static unsigned char v[4096];memset(v,7,sizeof v);std::thread w([&]{assert(f.grant(v,sizeof v));});while(!gNullt)std::this_thread::yield();uint64_t t=jetzt();{NVRMDisplayGate c(kDisplayGateCursor);}double m=ms(t);w.join();assert(gNulltMitSperre==0&&m<20&&!gEinfuegenOhne);for(unsigned char c:v)assert(!c);assert(gGate.tief==0);puts("ok: Nullen ohne Sperre, Eintragen wieder mit Sperre, Speicher leer");}
 assert(gGatePasses[kDisplayGateVramGrant]==2);
 puts("bestanden");}
'''
def lauf(s,san=''):
    f=''.join(heb(s,a).replace(K,'FB::') for a in ('bool '+K+'waitFlipDone(','int '+K+'priorFlipState(','bool '+K+'awaitPriorFlip('))
    q=T.replace('KLASSE',klasse(s)).replace('FUNKTIONEN',f).replace('FLIPKOPF',flipkopf(s)).replace('NULLEN',nullen(s))
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d)/'t.cpp'; p.write_text(q); b=subprocess.run(['c++','-std=c++17','-O1','-w',*([san] if san else []),str(p),'-o',d+'/t'],capture_output=True,text=True)
        assert not b.returncode,b.stderr[:3000]
        try: return subprocess.run([d+'/t'],capture_output=True,text=True,timeout=30)
        except subprocess.TimeoutExpired: return subprocess.CompletedProcess([],1,'FEHLER Zeitueberschreitung','')
r=lauf(S); print(r.stdout.strip()); assert r.returncode==0 and 'bestanden' in r.stdout,r.stderr[:1500]
def neg(n,*p):
    s=S
    for a,b in p: assert s.count(a)==1,(n,a,s.count(a)); s=s.replace(a,b)
    r=lauf(s); assert r.returncode,'Gegenprobe unerkannt: '+n; print('Gegenprobe erkannt:',n,'|',next((z for z in r.stdout.splitlines() if 'FEHLER' in z),'Absturz')[:90])
neg('kein Warten vor der Sperre (bisheriges Verhalten)',('    const bool landed = awaitPriorFlip();','    const bool landed = true;'))
neg('Sperre beim Schlafen behalten',('        IORecursiveLockUnlock(lock);\n        if (!wait) break;','        if (!wait) { IORecursiveLockUnlock(lock); break; }'))
neg('Status ohne Sperre lesen',('        IORecursiveLockLock(lock);\n        NvBool pending = NV_FALSE;','        NvBool pending = NV_FALSE;'),('        const uint64_t limitUs = wait && !end ? flipWaitUs() : 0;\n        IORecursiveLockUnlock(lock);','        const uint64_t limitUs = wait && !end ? periode*5/4 : 0;'))
neg('zweite volle Wartezeit in der Sperre',('    fPriorAwaited = !landed;\n',''))
neg('Merker bleibt stehen',('    fPriorAwaited = false;\n    const bool done','    const bool done'))
neg('ohne Obergrenze',('{ landed = false; break; }','{ end = 0; }'))
neg('stop() nicht beachtet',(' || OSAddAtomic(0, &fStopping)) return false;\n    fPriorAwaited',') return false;\n    fPriorAwaited'))
neg('keine Referenz',('    retain(); NVRMCallReference self(this);   // stop() gets the gate while this thread','    // stop() gets the gate while this thread'))
neg('wer die Sperre haelt, gibt sie nicht frei',(' || IORecursiveLockHaveLock(lock)) return true;',') return true; if (IORecursiveLockHaveLock(lock)) { gSchlafMitSperre=-1000000; }'))
neg('Nullen in der Sperre',('    gate.leave();\n    const uint64_t zero0','    const uint64_t zero0'),('    q[0] = 0;\n    gate.enter();\n','    q[0] = 0;\n'))
neg('nach dem Nullen nicht wieder gesperrt',('    q[0] = 0;\n    gate.enter();\n','    q[0] = 0;\n'))
r=lauf(S,'-fsanitize=address,undefined'); assert r.returncode==0 and not r.stderr.strip(),(r.stdout[-400:],r.stderr[:1500]); print('mit Address- und UB-Sanitizer: bestanden')
print('Alle Pruefungen bestanden')
