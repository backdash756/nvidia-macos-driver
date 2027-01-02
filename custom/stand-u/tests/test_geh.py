"""Korrekturen G (Flip-Cache), E (Zwischenpuffer, Zeitpunkte) und H (Messzaehler): echte Quelltextstuecke, nachgebildete Umgebung."""
import pathlib,subprocess,sys,tempfile
from concurrent.futures import ThreadPoolExecutor
D=pathlib.Path(__file__).resolve().parent; R=pathlib.Path(sys.argv[1] if len(sys.argv)>1 else D/'src_neu3').resolve()
fb=(R/'kexts/NVRMFB/fb/nvrm-fb.cpp').read_text(); ac=(R/'kexts/NVRM/accel/nvrm-accel.cpp').read_text(); A=pathlib.Path(sys.argv[2]) if len(sys.argv)>2 else D/'src_neu2'  # Vergleichsstand vor G und H (A2+D), nur fuer das Modell zu G
alt=(A/'kexts/NVRMFB/fb/nvrm-fb.cpp').read_text()
def cut(s,a,b,z=0): i=s.index(a); return s[i:s.index(b,i)+z]
def region(s): return cut(s,'    struct NvKmsKapiSurface *surf = mem ? nullptr : fSurf;','    struct NvKmsKapiRequestedModeSetConfig *cfg =')
P=r'''
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <mutex>
#include <set>
#include <thread>
#include <vector>
typedef int32_t SInt32; typedef int64_t SInt64; typedef uint64_t UInt64,NvU64; typedef uint32_t NvU32;
static SInt64 OSAddAtomic64(SInt64 d,volatile SInt64*p){return __atomic_fetch_add(p,d,__ATOMIC_SEQ_CST);}
static SInt32 OSIncrementAtomic(volatile SInt32*p){return __atomic_fetch_add(p,1,__ATOMIC_SEQ_CST);}
static bool OSCompareAndSwap64(UInt64 a,UInt64 b,volatile UInt64*p){return __atomic_compare_exchange_n(p,&a,b,false,__ATOMIC_SEQ_CST,__ATOMIC_SEQ_CST);}
'''
GT=r'''
#include "nvrm-allocation-table.h"
struct NvKmsKapiMemory{int x;}; struct NvKmsKapiSurface{UInt64 cookie;};
static NVRMAllocationTable<NvKmsKapiMemory,4096> gAllocations;
struct NMFlickerLink{unsigned sequence,sid;}; enum{NM_CACHE_HIT,NM_CACHE_EVICT,NM_CACHE_NEW}; template<class...A> static void nmFlicker(A...){}
enum{NV_KMS_FLIP_RESULT_IN_PROGRESS=2,NvKmsSurfaceMemoryFormatX8R8G8B8=1,kPriorDone=0,kPriorLate,kPriorStuck}; static volatile SInt32 gFlipLatchLate;
struct NvKmsKapiCreateSurfaceParams{struct{NvKmsKapiMemory*memory;unsigned offset,pitch;}planes[4];unsigned width,height,format;};
typedef int IOInterruptState; struct IOSimpleLock{}; static int IOSimpleLockLockDisableInterrupt(IOSimpleLock*){return 0;} static void IOSimpleLockUnlockEnableInterrupt(IOSimpleLock*,int){}
static UInt64 aktCookie; static int lebend,pins; static std::set<NvKmsKapiSurface*> offen;
struct Kms{ int neu=0,weg=0; NvKmsKapiSurface*front=nullptr; NvKmsKapiMemory*dupMemory(void*,void*,NvKmsKapiMemory*m){pins++;return new NvKmsKapiMemory(*m);} void freeMemory(void*,NvKmsKapiMemory*p){pins--;delete p;}
 NvKmsKapiSurface*createSurface(void*,NvKmsKapiCreateSurfaceParams*){neu++;auto*s=new NvKmsKapiSurface{aktCookie};offen.insert(s);return s;} void destroySurface(void*,NvKmsKapiSurface*s){assert(s!=front);assert(offen.erase(s));weg++;delete s;} };
GLOBAL
struct FB{ Kms kms,*fKms=&kms; void*fDev=this; unsigned fHead=0; UInt64 fTraceFlip=0; NvKmsKapiSurface*fSurf=nullptr,*fFrontSurf=nullptr; bool fSubmissionFaulted=false,ablehnen=false; int prior=0;
 struct NVFlipEntry{NvKmsKapiMemory*mem;NvKmsKapiSurface*surf;unsigned w,h,pitch;UInt64 FELD,cookie;NvKmsKapiMemory*pin;}; NVFlipEntry fFlipCache[16]={}; UInt64 fFlipUse=0; IOSimpleLock*fFlipCacheLock=nullptr; unsigned fFlipCacheN=0;
 int priorFlipState(){return prior;} void flipFaultLog(const char*){} void armFaultReset(){}
 bool flip(NvKmsKapiMemory*mem,UInt64 cookie,int*rcOut=nullptr,unsigned w=3840,unsigned h=2160,unsigned pitch=15360){ const NMFlickerLink*link=nullptr;unsigned long long bar1=0; if(mem&&!gAllocations.size(mem,cookie))return false; aktCookie=cookie;
  REGION
  assert(!mem||surf->cookie==cookie); if(ablehnen)return false; fFrontSurf=surf; kms.front=surf; return true; }
 int tote(){int n=0;for(auto&e:fFlipCache)if(e.surf&&!gAllocations.size(e.mem,e.cookie))n++;return n;}
};
static NvKmsKapiMemory speicher[64]; struct B{NvKmsKapiMemory*m;UInt64 c;}; static std::vector<NvKmsKapiMemory*> frei;
static B hole(){auto*m=frei.back();frei.pop_back();B b{m,gAllocations.insert(m,64<<20)};assert(b.c);VOR return b;} static void gib(B b){assert(gAllocations.remove(b.m,b.c));VOR frei.push_back(b.m);}
'''
GM=r'''
int main(){ for(auto&m:speicher)frei.push_back(&m);
 {FB f;B b[3]={hole(),hole(),hole()}; for(int i=0;i<3000;i++){assert(f.flip(b[i%3].m,b[i%3].c));B x=hole();gib(x);} assert(f.kms.neu==3&&gCntFlipMiss==3&&gCntFlipHit==2997);   // fremde Zuteilungen kosten nichts
  // Adresse wird wiederverwendet: nie die alte Flaeche (Schwarzbildfehler)
  B a=b[0];gib(a);B n=hole();assert(n.m==a.m&&n.c!=a.c);assert(!f.flip(a.m,a.c));assert(f.flip(n.m,n.c)&&f.fFrontSurf->cookie==n.c);b[0]=n;assert(f.tote()==0);
  // Moduswechsel: alte Puffer verschwinden mit den neuen, Speicher bleibt nicht gebunden
  for(int r=0;r<200;r++){for(auto&x:b)gib(x);for(auto&x:b)x=hole();for(int i=0;i<9;i++)assert(f.flip(b[i%3].m,b[i%3].c));assert(f.tote()==0&&pins<=5);}
  // andere Groesse derselben Zuteilung ist ein eigener Eintrag
  int k=f.kms.neu;assert(f.flip(b[0].m,b[0].c,nullptr,1920,1080,7680));assert(f.flip(b[0].m,b[0].c));assert(f.kms.neu==k+1); for(auto&x:b)gib(x);}
 {FB f;std::vector<B> b;for(int i=0;i<16;i++)b.push_back(hole());for(int r=0;r<50;r++)for(auto&x:b)assert(f.flip(x.m,x.c));assert(f.kms.neu==16);            // 16 lebende passen
  B x=hole();assert(f.flip(x.m,x.c));assert(f.kms.neu==17);int k=f.kms.neu;for(int i=1;i<16;i++)assert(f.flip(b[i].m,b[i].c));assert(f.kms.neu==k);            // der aelteste ging
  // voriger Flip noch unterwegs: Bild faellt aus, nichts wird geloescht; haengt er, Stoerung
  B y=hole();int rc=0,w=f.kms.weg;f.prior=kPriorLate;assert(!f.flip(y.m,y.c,&rc)&&rc==NV_KMS_FLIP_RESULT_IN_PROGRESS&&f.kms.weg==w&&!f.fSubmissionFaulted);f.prior=kPriorStuck;assert(!f.flip(y.m,y.c,&rc)&&f.fSubmissionFaulted&&f.kms.weg==w);
  f.prior=0;gib(b[15]);assert(f.fFrontSurf->cookie==b[15].c);assert(f.flip(y.m,y.c));B z=hole();assert(f.flip(z.m,z.c)&&f.tote()==0);b.pop_back();for(auto&q:b)gib(q);gib(x);gib(y);gib(z);}
 {FB f;std::vector<B> b;for(int i=0;i<16;i++)b.push_back(hole());for(auto&x:b)assert(f.flip(x.m,x.c));assert(f.flip(b[0].m,b[0].c));assert(f.flip(b[1].m,b[1].c));B x=hole();assert(f.flip(x.m,x.c));int k=f.kms.neu;assert(f.flip(b[0].m,b[0].c)&&f.kms.neu==k); // Treffer zaehlt als benutzt
  // vorn steht der aelteste Eintrag (alle neueren Flips abgelehnt): er darf trotzdem nicht gehen
  f.ablehnen=true;for(int r=0;r<3;r++)for(int i=1;i<16;i++)f.flip(b[i].m,b[i].c);B y=hole();f.flip(y.m,y.c);f.ablehnen=false;k=f.kms.neu;assert(f.fFrontSurf->cookie==b[0].c&&f.flip(b[0].m,b[0].c)&&f.kms.neu==k);for(auto&q:b)gib(q);gib(x);gib(y);}
 srand(7);{FB f[3];std::vector<B> b;for(int i=0;i<200000;i++){int q=rand()%100;if((q<10&&b.size()<60)||b.size()<4)b.push_back(hole());else if(q<20){size_t j=rand()%b.size();gib(b[j]);b.erase(b.begin()+j);}else{auto&x=b[rand()%b.size()];assert(f[rand()%3].flip(x.m,x.c));}}}
 assert(gCntFlipEvictStale>0&&gCntFlipEvictLive>0); puts("OK"); }
'''
VM=r'''
int main(){ for(auto&m:speicher)frei.push_back(&m); FB f; B b[3]={hole(),hole(),hole()}; for(int i=0;i<15649;i++){assert(f.flip(b[i%3].m,b[i%3].c)); if(i%6==0){B x=hole();gib(x);}} printf("%d\n",f.kms.neu); }
'''
glob_neu=cut(fb,'static volatile SInt64 gCntFlipHit','\n',1)+(cut(fb,'static volatile SInt64 gCntFlipEvictStale','\n',1) if 'gCntFlipEvictStale' in fb else ''); glob_alt=cut(alt,'static volatile SInt64 gFlipEpoch = 1;','\nclass NVRMFBClaim')
def g(reg,neu,main): return P+GT.replace('GLOBAL',glob_neu if neu else glob_alt).replace('FELD','used' if neu else 'epoch').replace('VOR','' if neu else 'advanceFlipEpoch();').replace('REGION',reg)+main
# ---- E
stage=cut(ac,'static bool gNVSVStageScattered;','\n}\n',3); mitY='NVSurfWaiter who' in ac   # ab Patch 0027 nennt der Aufrufer sich selbst; geprueft wird dasselbe
warte=cut(ac,'static bool nvSurfWaitReady(unsigned int id, NVSurfWaiter who, bool discardOnTimeout)' if mitY else 'static bool nvSurfWaitReady(unsigned int id, bool discardOnTimeout)','\n}\n',3)
if mitY: warte=cut(ac,'enum NVSurfWaiter {','\n',1)+cut(ac,'struct NVSurfWaitStat {','\n',1)+cut(ac,'static NVSurfWaitStat gSurfWaitStat','\n',1)+warte+'static bool nvSurfWaitReady(unsigned int id,bool d){return nvSurfWaitReady(id,kSurfWaitCopy,d);}\n'
E=P+r'''
typedef uint64_t IOByteCount; typedef uint64_t vm_size_t; enum{kIODirectionInOut=3,kIOMemoryPhysicallyContiguous=16,kIOMemoryMapperNone=1,kIOReturnSuccess=0}; static const unsigned long long PAGE_SIZE=4096;
static int lebt,vorb,lauf,angelegt; static bool leer;
struct IOBufferMemoryDescriptor{uint64_t n; static IOBufferMemoryDescriptor*withOptions(int,vm_size_t n,vm_size_t){angelegt++;if(leer)return nullptr;lebt++;return new IOBufferMemoryDescriptor{n};} int prepare(){vorb++;return 0;} void complete(){vorb--;} void release(){lebt--;delete this;} uint64_t getLength(){return n;}
 uint64_t getPhysicalSegment(uint64_t o,IOByteCount*l,int){*l=lauf?4096*lauf:n-o;return 0x1000000;}};
static std::vector<int> logs; 
#define ALOG(...) logs.push_back(1)
static IOBufferMemoryDescriptor*gNVSVStageBuf; static unsigned gNVSVStageBackoff,gNVSVStageNoBuf;
'''+stage+r'''
typedef std::mutex IOLock; static void IOLockLock(IOLock*l){l->lock();} static void IOLockUnlock(IOLock*l){l->unlock();}
static uint64_t uhr=1000; static uint64_t mach_absolute_time(){return uhr;} static void absolutetime_to_nanoseconds(uint64_t a,uint64_t*o){*o=a;} enum{kMillisecondScale=1000000,THREAD_UNINT=0}; static void clock_interval_to_deadline(unsigned v,unsigned s,uint64_t*o){*o=uhr+(uint64_t)v*s;}
static const unsigned kSurfGpuWaitMs=100; struct{unsigned id,seq;}gSurfPend[32]; static IOLock lk,*gSurfPendLock=&lk; static int gSurfGpuOn=1,gSurfWaitMaxUs; static SInt64 gCntSurfWaits,gCntSurfTimeouts; static int fertig;
static void IOLockSleepDeadline(IOLock*,void*,uint64_t d,int){if(fertig){uhr+=2000000;gSurfPend[3].id=0;}else uhr=d;}
'''+warte+r'''
int main(){ auto*b=nvSVStage(5000);assert(b&&b->n==1<<20&&nvSVStage(1<<20)==b&&angelegt==1);auto*c=nvSVStage(33177600);assert(c&&c->n==33554432&&lebt==1&&vorb==1);assert(!nvSVStage(65ull<<20)); // ohne IOMMU wie bisher
 gNVSVStageBuf->complete();gNVSVStageBuf->release();gNVSVStageBuf=nullptr;leer=true;assert(!nvSVStage(5000)&&gNVSVStageBackoff==1024);leer=false;gNVSVStageBackoff=0;
 lauf=1;logs.clear();angelegt=0;for(int i=0;i<50;i++)assert(!nvSVStage(33177600));assert(angelegt==1&&!lebt&&!vorb&&logs.size()==1&&!gNVSVStageBuf);                                     // verstreut: einmal, nichts bleibt belegt
 logs.clear();for(int i=0;i<200;i++){gSurfPend[3]={9,1};assert(!nvSurfWaitReady(9,true)&&!gSurfPend[3].id);}assert(gCntSurfTimeouts==200&&logs.size()==16+3);
 logs.clear();gSurfPend[3]={9,1};assert(!nvSurfWaitReady(9,false)&&gSurfPend[3].id==9);fertig=1;assert(nvSurfWaitReady(9,true)&&gCntSurfWaits==1&&logs.empty()&&nvSurfWaitReady(5,true)&&gCntSurfWaits==1); puts("OK");}
'''
# ---- H
H=P+r'''
typedef std::recursive_mutex IORecursiveLock; static IORecursiveLock L; static IORecursiveLock*startLock(){return &L;} static void IORecursiveLockLock(IORecursiveLock*l){l->lock();} static void IORecursiveLockUnlock(IORecursiveLock*l){l->unlock();}
#include <chrono>
static uint64_t mach_absolute_time(){return std::chrono::steady_clock::now().time_since_epoch().count();} static void absolutetime_to_nanoseconds(uint64_t a,uint64_t*o){*o=a;} static std::atomic<int> spur{0}; static bool an; static bool nmFlickerEnabled(){return an;} enum{NM_DISPLAY_GATE}; template<class...A> static void nmFlicker(A...){spur++;}
'''.replace('#include <chrono>','#include <chrono>\n#include <atomic>')+cut(fb,'enum NVRMDisplayGatePath : uint32_t {','// The display gate with a deadline')+r'''
static void schlaf(int ms){std::this_thread::sleep_for(std::chrono::milliseconds(ms));}
int main(){ std::vector<std::thread> t; for(int k=0;k<4;k++)t.emplace_back([]{for(int i=0;i<5;i++){NVRMDisplayGate g(kDisplayGateFlip,0);assert(g.valid());schlaf(3);}}); for(auto&x:t)x.join();
 assert(gGatePasses[kDisplayGateFlip]==20&&gGateHeldNs[kDisplayGateFlip]>=60000000&&gGateHeldMaxNs[kDisplayGateFlip]>=3000000&&gGateHeldMaxNs[kDisplayGateFlip]<=gGateHeldNs[kDisplayGateFlip]&&gGateWaitNs[kDisplayGateFlip]>=40000000&&!spur);
 assert(!gGatePasses[kDisplayGateOther]); an=true;{NVRMDisplayGate g(kDisplayGateVramGrant);schlaf(2);}assert(spur==1&&gGatePasses[kDisplayGateVramGrant]==1);{NVRMDisplayGate g(kDisplayGateCursor);}assert(spur==1);
 volatile SInt64 s=0,m=0;nvrmStatMax(&m,5);nvrmStatMax(&m,3);assert(m==5);nvrmStatSince(mach_absolute_time(),&s,&m);assert(s>=0&&m>=5); puts("OK");}
'''
mitG='gFlipEpoch' not in fb
if not mitG: fb_g=None; print('HINWEIS: Quellbaum ohne G, es werden nur E und H geprueft')
reg=region(fb); J=[('G',g(reg,1,GM),'address,undefined'),('E',E,'address,undefined'),('H',H,'thread'),('H',H,'address,undefined')]
def gp(n,q,a,b): assert q.count(a)==1,(n,a); return (n+': '+a[:70],q.replace(a,b),'address,undefined')
qg,C=g(reg,1,GM),[]
if not mitG: J=J[1:]
else: C+=[gp('G',qg,a,b) for a,b in [('cookie && fFlipCache[i].cookie == cookie && ',''),('fFlipCache[i].surf && fFlipCache[i].surf != fFrontSurf && !gAllocations','fFlipCache[i].surf && !gAllocations'),
  ('slot = i; stale = true; }','; }'),('fFlipCache[i].used < fFlipCache[slot].used','fFlipCache[i].used > fFlipCache[slot].used'),('surf = fFlipCache[i].surf; fFlipCache[i].used = ++fFlipUse; break;','surf = fFlipCache[i].surf; break;'),('fFlipCache[i].surf != fFrontSurf && (slot == 16','(slot == 16'),('if (entry.pin) fKms->freeMemory(fDev, entry.pin);','')]]
C+=[gp('E',E,a,b) for a,b in [('gNVSVStageScattered = true;',''),('b->complete(); b->release();\n            return nullptr;','return nullptr;'),('run < want','false'),('before < 16 || ','')]]
C+=[gp('H',H,a,b) for a,b in [('OSAddAtomic64((SInt64)heldNs, &gGateHeldNs[path]);',''),('OSAddAtomic64(1, &gGatePasses[path]);','gGatePasses[path] = 1;'),('value > old','true')]]
with tempfile.TemporaryDirectory() as d:
    def go(a):
        n,(name,q,san)=a; c=pathlib.Path(d)/f't{n}.cpp'; c.write_text(q); subprocess.run(['clang++','-std=c++17','-w','-g',f'-fsanitize={san}','-fno-sanitize-recover=all','-I',str(R/'kexts/NVRMFB/fb'),str(c),'-o',str(c)+'.x'],check=True)
        try: return subprocess.run([str(c)+'.x'],capture_output=True,text=True,timeout=50)
        except subprocess.TimeoutExpired: return None
    V=[] if not mitG else [('v',g(region(alt),0,VM),'address,undefined'),('v',g(reg,1,VM),'address,undefined')]
    with ThreadPoolExecutor(6) as ex: rs=list(ex.map(go,enumerate(J+V+C)))
    for (n,*_),r in zip(J,rs): print(n,r.stdout.strip(),r.stderr[-1500:]); assert r.returncode==0
    if V: v=[int(r.stdout) for r in rs[len(J):len(J)+2]]; print(f'Modell, 15649 Flips mit 3 Puffern, bei jedem 6. eine fremde Zuteilung: neu angelegte Flaechen vorher {v[0]}, nachher {v[1]}'); assert v[1]==3<v[0]
    bad=[c[0] for c,r in zip(C,rs[len(J)+2:]) if r is not None and r.returncode==0]
    if bad: sys.exit('GEGENPROBE NICHT ERKANNT:\n'+'\n'.join(bad))
print(('G, ' if mitG else '')+f'E, H: bestanden, {len(C)} Gegenproben erkannt')
