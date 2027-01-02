"""Verhaltenstest A2 und D: Funktionen werden aus dem echten Quelltext gezogen, NVKMS ist nachgebildet."""
import pathlib,subprocess,sys,tempfile
from concurrent.futures import ThreadPoolExecutor
R=pathlib.Path(sys.argv[1] if len(sys.argv)>1 else 'src_neu2'); fb=(R/'kexts/NVRMFB/fb/nvrm-fb.cpp').read_text()
def fn(sig):
    i=fb.index(sig+'\n{'); return fb[i:fb.index('\n}\n',i)+3].replace('NVRMNVDAFramebuffer','FB')
code=''.join(fn(s) for s in ('bool NVRMNVDAFramebuffer::recoverSubmission()','bool NVRMNVDAFramebuffer::resetFaultedHead()','void NVRMNVDAFramebuffer::armFaultReset()',
 'void NVRMNVDAFramebuffer::faultResetFire(thread_call_param_t p0, thread_call_param_t)','bool NVRMNVDAFramebuffer::readModeList()',
 'bool NVRMNVDAFramebuffer::edidModeFor(const IODetailedTimingInformationV2 *d, struct NvKmsKapiDisplayMode *out)'))
i=fb.index('static const uint64_t kModeListNs'); konst=fb[i:fb.index('\n',i)+1]
SRC=r'''
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <thread>
#include <atomic>
#include <vector>
typedef int32_t SInt32; typedef uint32_t NvU32; typedef uint64_t NvU64; typedef bool NvBool; enum{NV_FALSE=0,NV_TRUE=1};
typedef void*thread_call_param_t; typedef void*thread_call_t; enum{NVKMS_KAPI_LAYER_PRIMARY_IDX=0,NV_KMS_FLIP_RESULT_SUCCESS=0,kSecondScale=1000000000};
#define FBLOG(...) ((void)0)
static std::atomic<uint64_t> clk{1000000000000ull}; static std::atomic<long> heap{0};
static uint64_t mach_absolute_time(){return clk;} static void absolutetime_to_nanoseconds(uint64_t a,uint64_t*o){*o=a;}
static void clock_interval_to_deadline(unsigned v,uint64_t s,uint64_t*o){*o=clk+v*s;}
static SInt32 OSAddAtomic(SInt32 d,volatile SInt32*p){return __atomic_fetch_add(p,d,__ATOMIC_SEQ_CST);}
static void*IOMalloc(size_t n){heap+=(long)n;return malloc(n);} static void IOFree(void*p,size_t n){heap-=(long)n;free(p);}
static void nvu_zero(void*p,size_t n){memset(p,0,n);}
using IOLock=std::mutex; static void IOLockLock(IOLock*l){l->lock();} static void IOLockUnlock(IOLock*l){l->unlock();}
struct NvKmsKapiSurface{int x;};
struct NvKmsKapiDisplayModeTimings{NvU32 hVisible,vVisible,hTotal,vTotal;NvU64 pixelClockHz;};
struct NvKmsKapiDisplayMode{NvKmsKapiDisplayModeTimings timings;};
struct IODetailedTimingInformationV2{NvU32 horizontalActive,horizontalBlanking,verticalActive,verticalBlanking;NvU64 pixelClock;};
struct NvKmsKapiHeadRequestedConfig{struct{NvBool bActive;NvU32 numDisplays;}modeSetConfig;struct{NvBool activeChanged,displaysChanged;}flags;};
struct NvKmsKapiRequestedModeSetConfig{NvU32 headsMask;NvKmsKapiHeadRequestedConfig headRequestedConfig[4];};
struct NvKmsKapiModeSetReplyConfig{int flipResult;};
static void nvrmHeadConfigBaseline(NvKmsKapiHeadRequestedConfig*){}
static volatile SInt32 gModeListEpoch=0;
struct Kms{ bool pend=true,offOk=true,kopfAn=true; int offs=0; std::vector<NvKmsKapiDisplayMode> modi; std::atomic<int> reads{0}; int evBeiLesen=-1,fehlerBei=-1;
 bool getFlipPendingStatus(void*,unsigned,int,NvBool*p){*p=pend;return true;}
 NvBool applyModeSetConfig(void*,NvKmsKapiRequestedModeSetConfig*c,NvKmsKapiModeSetReplyConfig*r,NvBool commit){auto&h=c->headRequestedConfig[1];
  assert(commit&&c->headsMask==2&&!h.modeSetConfig.bActive&&!h.modeSetConfig.numDisplays&&h.flags.activeChanged&&h.flags.displaysChanged);offs++;r->flipResult=0;if(offOk)kopfAn=false;return offOk;}
 int getDisplayMode(void*,unsigned,NvU32 i,NvKmsKapiDisplayMode*m,NvBool*v,NvBool*){if(!i)reads++; if((int)i==fehlerBei)return -1; if((int)i==evBeiLesen){evBeiLesen=-1;OSAddAtomic(1,&gModeListEpoch);}
  if(i>=modi.size())return 0;*m=modi[i];*v=(i!=3);return 1;} };
struct NVRMDisplayGate{bool valid(){return true;}}; struct NVRMCallReference{NVRMCallReference(void*){}};
struct FB{Kms*fKms;void*fDev=this;unsigned fHead=1,fDisplay=0x100;bool fSubmissionFaulted=false,fSubmissionSeen=true,fPendingFrame=false,fProxy=false,fSurActive=false,fCurShownKnown=true;
 uint64_t fFlipSubmitAbs=0,fTracePending=7;NvKmsKapiSurface*fFrontSurf=nullptr,*fSurf=nullptr,*fPendingFront=nullptr;NvKmsKapiDisplayMode fMode={},fPendingMode={};
 unsigned fFaultRecoveries=0,fFaultRetries=0,fFaultResets=0,fFaultResetTries=0;bool fFaultDark=false,gpu=true;
 volatile SInt32 fStopping=0;bool fDpyLost=false,fHeadSlept=false,fPowerOn=true,fModeSet=true;thread_call_t fFaultReset=this;
 std::vector<uint64_t> termine; std::vector<int> reflipAntwort; int reflips=0; // 1 ok, 0 abgelehnt, -1 neue Stoerung
 void setProperty(const char*,unsigned long long,unsigned){} bool rmGpuReady(){return gpu;} void scheduleCall(thread_call_t,uint64_t d){termine.push_back((d-clk)/1000000000ull);}
 bool reflip(){ if(!recoverSubmission()&&!resetFaultedHead())return false; int a=reflips<(int)reflipAntwort.size()?reflipAntwort[reflips]:1;reflips++; if(a==1){fSubmissionSeen=true;fFaultDark=false;fKms->kopfAn=true;return true;} fSubmissionSeen=false; if(a<0)stoerung(); return false;}
 void stoerung(){armFaultReset();fSubmissionSeen=true;fSubmissionFaulted=true;fPendingMode.timings.hVisible=1920;fFlipSubmitAbs=clk;}
 bool recoverSubmission();bool resetFaultedHead();void armFaultReset();static void faultResetFire(thread_call_param_t,thread_call_param_t);
 static const unsigned kModeListMax=256;NvKmsKapiDisplayMode*fModeList=nullptr;unsigned fModeListN=0,fEdidHits=0;bool fModeListValid=false;SInt32 fModeListEpoch=0;uint64_t fModeListAbs=0;IOLock*fModeListLock=new IOLock;
 unsigned fModeListAsks=0,fModeListReads=0;uint64_t fModeListNs=0;bool readModeList();bool edidModeFor(const IODetailedTimingInformationV2*,NvKmsKapiDisplayMode*);
 ~FB(){if(fModeList)IOFree(fModeList,kModeListMax*sizeof*fModeList);delete fModeListLock;} };
'''+konst+code+r'''
static IODetailedTimingInformationV2 dt(NvU32 w,NvU32 h,NvU64 pc){return{w,280,h,45,pc};}
static NvKmsKapiDisplayMode mo(NvU32 w,NvU32 h,NvU64 pc){return{{w,h,w+280,h+45,pc}};}
int main(){NvKmsKapiSurface home,neu; 
 // ---- A2: der Fall von 02:44. Abschluss kommt nie, Moduswechsel nicht uebernommen
 {Kms k;FB f;f.fKms=&k;f.fSurf=f.fFrontSurf=&home;f.fPendingFront=&neu;f.stoerung();
  assert(!f.recoverSubmission()); assert(f.recoverSubmission()||f.resetFaultedHead());
  assert(!f.fSubmissionFaulted&&!f.fSubmissionSeen&&f.fFaultDark&&!k.kopfAn&&k.offs==1&&f.fFrontSurf==&home&&!f.fCurShownKnown&&f.fFaultResets==1&&!f.fTracePending);
  assert(f.resetFaultedHead()&&k.offs==1);}                                     // gesund: schaltet nichts ab
 {Kms k;k.offOk=false;FB f;f.fKms=&k;f.fSurf=&home;f.stoerung();assert(!f.resetFaultedHead()&&f.fSubmissionFaulted&&!f.fFaultDark);} // abgelehnt: bleibt gesperrt
 for(int c=0;c<3;c++){Kms k;FB f;f.fKms=&k;f.fSurf=&home;f.stoerung();if(c==0)f.gpu=false;if(c==1)f.fProxy=true;if(c==2)f.fSurActive=true;assert(!f.resetFaultedHead()&&k.offs==0&&f.fSubmissionFaulted);}
 // Zeitgeber: macOS fragt nicht mehr, der Kopf kommt trotzdem zurueck
 {Kms k;FB f;f.fKms=&k;f.fSurf=&home;f.stoerung();assert(f.termine.size()==1&&f.termine[0]==2);FB::faultResetFire(&f,nullptr);assert(k.kopfAn&&!f.fSubmissionFaulted&&!f.fFaultDark&&f.termine.size()==1);
  FB::faultResetFire(&f,nullptr);assert(k.offs==1&&f.reflips==1);}              // gesund: Zeitgeber tut nichts
 // nur verspaetet: Korrektur A genuegt, kein Abschalten
 {Kms k;FB f;f.fKms=&k;f.fSurf=&home;f.stoerung();f.fPendingMode=f.fMode;f.fPendingFrame=true;f.fPendingFront=&home;k.pend=false;FB::faultResetFire(&f,nullptr);assert(!k.offs&&!f.reflips&&!f.fSubmissionFaulted&&f.fFaultRecoveries==1);}
 // altes Bildsignal wird abgelehnt: dunkel, weitere Versuche, am Ende hell
 {Kms k;FB f;f.fKms=&k;f.fSurf=&home;f.reflipAntwort={0,0,1};f.stoerung();for(int i=0;i<3;i++)FB::faultResetFire(&f,nullptr);assert(k.kopfAn&&!f.fFaultDark&&k.offs==1&&(f.termine==std::vector<uint64_t>{2,4,8}));}
 // stoert immer: hoechstens sechs Versuche, dann Ruhe. Auch bei abgelehntem Abschalten
 {Kms k;FB f;f.fKms=&k;f.fSurf=&home;f.reflipAntwort=std::vector<int>(50,-1);f.stoerung();for(size_t i=0;i<f.termine.size();i++){assert(i<50);FB::faultResetFire(&f,nullptr);}assert((f.termine==std::vector<uint64_t>{2,4,8,16,32,32})&&k.offs==6);}
 {Kms k;k.offOk=false;FB f;f.fKms=&k;f.fSurf=&home;f.stoerung();for(size_t i=0;i<f.termine.size();i++){assert(i<50);FB::faultResetFire(&f,nullptr);}assert(f.termine.size()==6&&k.offs==6&&f.fSubmissionFaulted);}
 for(int c=0;c<5;c++){Kms k;FB f;f.fKms=&k;f.fSurf=&home;f.stoerung();if(c==0)f.fDpyLost=true;if(c==1)f.fHeadSlept=true;if(c==2)f.fPowerOn=false;if(c==3)f.fStopping=1;if(c==4)f.fModeSet=false;FB::faultResetFire(&f,nullptr);assert(!k.offs&&!f.reflips);}
 // ---- D
 {Kms k;for(int i=0;i<60;i++)k.modi.push_back(mo(1000+i*16,800,100000000+i));FB f;f.fKms=&k;NvKmsKapiDisplayMode o;
  for(int q=0;q<200;q++){int i=q%60;auto d=dt(1000+i*16,800,100000000+i);bool r=f.edidModeFor(&d,&o);assert(r==(i!=3));if(r)assert(!memcmp(&o.timings,&k.modi[i].timings,sizeof o.timings));}
  assert(k.reads==1&&f.fModeListReads==1&&f.fModeListAsks==200);               // 200 Anfragen, einmal gelesen (ungueltiger Modus 3 wird nie geliefert)
  auto d=dt(1000,800,100100000);assert(f.edidModeFor(&d,&o));d=dt(1000,800,100300000);assert(!f.edidModeFor(&d,&o));d=dt(1000,800,0);assert(!f.edidModeFor(&d,&o));
  k.modi={mo(1920,1080,148500000)};d=dt(1920,1080,148500000);assert(!f.edidModeFor(&d,&o));   // ohne Ereignis noch alte Liste
  OSAddAtomic(1,&gModeListEpoch);assert(f.edidModeFor(&d,&o)&&k.reads==2);d=dt(1000,800,100000000);assert(!f.edidModeFor(&d,&o)); // Ereignis: neue Liste
  k.modi={mo(1280,720,74250000)};clk+=1100000000ull;d=dt(1280,720,74250000);assert(f.edidModeFor(&d,&o)&&k.reads==3);          // nach 1 s immer neu
  clk+=1100000000ull;k.evBeiLesen=0;assert(f.edidModeFor(&d,&o));int r=k.reads;assert(f.edidModeFor(&d,&o)&&k.reads==r+1);      // Ereignis waehrend des Lesens
  clk+=1100000000ull;k.fehlerBei=1;assert(f.edidModeFor(&d,&o));r=k.reads;assert(f.edidModeFor(&d,&o)&&k.reads==r+1);           // Lesefehler: nicht merken
 }
 {Kms k;for(int i=0;i<300;i++)k.modi.push_back(mo(1000+i*16,800,100000000));FB f;f.fKms=&k;NvKmsKapiDisplayMode o;auto d=dt(1000+255*16,800,100000000);assert(f.edidModeFor(&d,&o));d=dt(1000+256*16,800,100000000);assert(!f.edidModeFor(&d,&o));}
 {Kms k;for(int i=0;i<60;i++)k.modi.push_back(mo(1000+i*16,800,100000000));FB f;f.fKms=&k;std::atomic<bool> aus{false};std::thread e([&]{while(!aus){OSAddAtomic(1,&gModeListEpoch);std::this_thread::yield();}});
  std::vector<std::thread> t;for(int q=0;q<4;q++)t.emplace_back([&]{NvKmsKapiDisplayMode o;for(int i=0;i<1500;i++){auto d=dt(1000+16*(i%3),800,100000000);assert(f.edidModeFor(&d,&o)&&o.timings.hVisible==d.horizontalActive);}});for(auto&x:t)x.join();aus=true;e.join();}
 assert(heap==0); puts("OK");}
'''
# Verdrahtung im echten Quelltext
def block(a,n): i=fb.index(a); return fb[i:i+n]
assert '!recoverSubmission() && !resetFaultedHead()' in block('IOReturn NVRMNVDAFramebuffer::switchMode(',400)
assert '!recoverSubmission() && !resetFaultedHead()' in block('bool NVRMNVDAFramebuffer::reflip()\n{',300)
import re; assert re.search(r'if \(!gate\.valid\(\) \|\| !recoverSubmission\(\) \|\| fFaultDark(?: \|\| OSAddAtomic\(0, &fStopping\))?\) return false;',block('bool NVRMNVDAFramebuffer::flipToMemory(struct NvKmsKapiMemory *mem, unsigned w, unsigned h,\n',1500))
assert 'return resetFaultedHead()' in block('bool NVRMNVDAFramebuffer::headOff()\n{',300)
assert fb.count('!fSurf || fHeadSlept || fFaultDark || fConsoleAperture')==5 and '&fFaultReset' in block('thread_call_t *calls[]',200)
for x in fb.split('fSubmissionFaulted = true')[:-1]: assert 'armFaultReset();' in x[-120:]   # jede Stoerung stellt den Zeitgeber
assert fb.count('fSubmissionFaulted = true')==3
assert fb.index('OSIncrementAtomic(&gModeListEpoch);   // the query above')<fb.index('fb->reflip();')
assert fb.count('OSIncrementAtomic(&gModeListEpoch)')==2
G=[('fSubmissionFaulted = false; fSubmissionSeen = false; fTracePending = 0;','fSubmissionSeen = false;'),('if (!ok) return false;\n    fSubmissionFaulted','fSubmissionFaulted'),
   ('|| fFaultResetTries >= 6','|| fFaultResetTries >= 60'),('me->fFaultResetTries == tries','false'),('if (me->fSubmissionFaulted && me->recoverSubmission()) return;',''),('me->fDpyLost || ',''),
   ('fProxy || fSurActive || ',''),('fModeListEpoch == OSAddAtomic(0, &gModeListEpoch)','true'),('age < kModeListNs','true'),('fModeListValid = whole','fModeListValid = true'),
   ('if (valid) list[n++] = m;','list[n++] = m;'),('if (old) IOFree(old, bytes);',''),('(pass || (fModeListValid','(pass && (fModeListValid'),('fModeListEpoch = epoch;','fModeListEpoch = OSAddAtomic(0, &gModeListEpoch);')]
with tempfile.TemporaryDirectory() as d:
    def go(a):
        n,src,san=a; c=pathlib.Path(d)/f't{n}.cpp'; c.write_text(src); subprocess.run(['clang++','-std=c++17','-w','-g',f'-fsanitize={san}',str(c),'-o',str(c)+'.x'],check=True)
        try: return subprocess.run([str(c)+'.x'],capture_output=True,text=True,timeout=40)
        except subprocess.TimeoutExpired: return None
    for a,b in G: assert SRC.count(a)==1,a
    jobs=[(0,SRC,'address,undefined'),(1,SRC,'thread')]+[(i+2,SRC.replace(a,b),'address,undefined') for i,(a,b) in enumerate(G)]
    with ThreadPoolExecutor(6) as ex: rs=list(ex.map(go,jobs))
    for r in rs[:2]: print(r.stdout.strip(),r.stderr[-1500:]); assert r.returncode==0
    for (a,_),r in zip(G,rs[2:]): assert r is None or r.returncode,'Gegenprobe nicht erkannt: '+a
print(f'A2 und D: bestanden (auch mit ThreadSanitizer), {len(G)} Gegenproben erkannt')
