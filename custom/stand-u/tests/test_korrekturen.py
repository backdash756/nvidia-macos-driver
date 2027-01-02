"""Verhaltenstest der Korrekturen A und B: Funktionen werden aus dem echten Quelltext gezogen."""
import pathlib,subprocess,sys,tempfile
R=pathlib.Path(sys.argv[1] if len(sys.argv)>1 else 'src_neu')
fb=(R/'kexts/NVRMFB/fb/nvrm-fb.cpp').read_text(); ac=(R/'kexts/NVRM/accel/nvrm-accel.cpp').read_text()
def fn(t,sig):
    i=t.index(sig+'\n{'); return t[i:t.index('\n}\n',i)+3]
rec=fn(fb,'bool NVRMNVDAFramebuffer::recoverSubmission()').replace('NVRMNVDAFramebuffer::','FB::')
i=ac.index('static const unsigned kIopAsyncRearmFlips'); blk=ac[i:ac.index('// WindowServer\'s next present waits here',i)]
SRC=r'''
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <thread>
#include <vector>
typedef int32_t SInt32; typedef uint32_t UInt32; typedef bool NvBool; enum{NV_FALSE=0,NV_TRUE=1};
#define NVKMS_KAPI_LAYER_PRIMARY_IDX 0
#define FBLOG(...) (logs++)
static int logs; static uint64_t clk=1000000000ull;
static uint64_t mach_absolute_time(){return clk;} static void absolutetime_to_nanoseconds(uint64_t a,uint64_t*o){*o=a;}
struct NvKmsKapiSurface{int x;}; struct NvKmsKapiDisplayMode{int w,hz;};
struct Kms{bool known=true,pend=true;int calls=0;bool getFlipPendingStatus(void*,unsigned,int,NvBool*p){calls++;*p=pend;return known;}};
struct FB{Kms*fKms;void*fDev=this;unsigned fHead=2;bool fSubmissionFaulted=true,fSubmissionSeen=true;uint64_t fFlipSubmitAbs=0;
 NvKmsKapiSurface*fFrontSurf=nullptr,*fSurf=nullptr,*fPendingFront=nullptr;NvKmsKapiDisplayMode fMode={3840,60},fPendingMode={3840,60};bool fPendingFrame=true;
 unsigned fFaultRecoveries=0,fFaultRetries=0;void setProperty(const char*,unsigned long long,unsigned){} bool recoverSubmission();};
'''+rec+r'''
static const unsigned kNvMaxFB=5; static int gIopAsync=1;
#define ALOG(...) (logs++)
static SInt32 OSIncrementAtomic(volatile SInt32*p){return __atomic_fetch_add(p,1,__ATOMIC_SEQ_CST);}
static bool OSCompareAndSwap(UInt32 o,UInt32 n,volatile UInt32*p){return __atomic_compare_exchange_n(p,&o,n,false,__ATOMIC_SEQ_CST,__ATOMIC_SEQ_CST);}
'''+blk+r'''
int main(){
 NvKmsKapiSurface home,a,b;
 {Kms k;FB f;f.fKms=&k;f.fSurf=&home;f.fFrontSurf=&a;f.fPendingFront=&a;
  assert(!f.recoverSubmission()&&f.fSubmissionFaulted);                       // noch offen: bleibt gestoert
  k.pend=false;k.known=false;assert(!f.recoverSubmission());                   // Status unbekannt: bleibt
  k.known=true;assert(f.recoverSubmission()&&!f.fSubmissionFaulted&&f.fFrontSurf==&a&&f.fFaultRecoveries==1);
  int c=k.calls;assert(f.recoverSubmission()&&k.calls==c);}                    // gesund: keine Abfrage
 {Kms k;k.pend=false;FB f;f.fKms=&k;f.fSurf=&home;f.fFrontSurf=&a;f.fPendingFront=&b;
  assert(f.recoverSubmission()&&f.fFrontSurf==&b);}                            // spaetes Bild gilt als vorn, bleibt im Cache
 {Kms k;k.pend=false;FB f;f.fKms=&k;f.fSurf=&home;f.fFrontSurf=&a;f.fPendingFront=&b;f.fPendingFrame=false;
  assert(!f.recoverSubmission()&&f.fFrontSurf==&a);}                           // halber Moduswechsel: bleibt
 {Kms k;k.pend=false;FB f;f.fKms=&k;f.fSurf=&home;f.fFrontSurf=&a;f.fPendingFront=&a;f.fPendingMode.hz=30;assert(!f.recoverSubmission());}
 {Kms k;k.pend=false;FB f;f.fKms=&k;f.fSurf=&home;f.fPendingFront=&home;f.fPendingFrame=false;assert(f.recoverSubmission());}
 {Kms k;k.pend=false;FB f;f.fKms=&k;f.fSubmissionSeen=false;assert(!f.recoverSubmission());}
 for(int i=0;i<3;i++){assert(nvAccelIopAsyncAllowed(2));nvAccelIopAsyncRefused(2);}
 assert(!nvAccelIopAsyncAllowed(2)&&nvAccelIopAsyncAllowed(0)&&nvAccelIopAsyncAllowed(1)&&nvAccelIopAsyncAllowed(3)&&gIopAsync==1);
 for(int i=0;i<119;i++)nvAccelIopSyncOutcome(2,true); assert(!nvAccelIopAsyncAllowed(2)); nvAccelIopSyncOutcome(2,false);
 for(int i=0;i<119;i++)nvAccelIopSyncOutcome(2,true); assert(!nvAccelIopAsyncAllowed(2)); nvAccelIopSyncOutcome(2,true); assert(nvAccelIopAsyncAllowed(2));
 for(int r=2;r<40;r++){for(int i=0;i<3;i++)nvAccelIopAsyncRefused(2);assert(!nvAccelIopAsyncAllowed(2));
  unsigned need=120u<<(r>11?10:r-1);for(unsigned i=0;i+1<need;i++)nvAccelIopSyncOutcome(2,true);assert(!nvAccelIopAsyncAllowed(2));nvAccelIopSyncOutcome(2,true);assert(nvAccelIopAsyncAllowed(2));}
 gIopAsync=0;assert(!nvAccelIopAsyncAllowed(0)&&!nvAccelIopAsyncAllowed(9));gIopAsync=1;
 std::vector<std::thread> t;for(int q=0;q<8;q++)t.emplace_back([]{for(int i=0;i<1000;i++)nvAccelIopAsyncRefused(4);});for(auto&x:t)x.join();
 assert(gIopAsHead[4].offCount==1&&!nvAccelIopAsyncAllowed(4)); puts("OK");}
'''
# Verdrahtung im echten Quelltext
assert 'gIopAsync = 0' not in ac and 'gIopAsyncRefuseRun' not in ac
for s in ('bool NVRMNVDAFramebuffer::flipToMemory(','IOReturn NVRMNVDAFramebuffer::switchMode(','bool NVRMNVDAFramebuffer::reflip('):
    b=fb[fb.index(s):][:1700]; assert b.index('NVRMDisplayGate gate')<b.index('recoverSubmission()'),s
with tempfile.TemporaryDirectory() as d:
    p=pathlib.Path(d)
    def go(src):
        (p/'t.cpp').write_text(src); subprocess.run(['clang++','-std=c++17','-Wall','-Wno-format','-fsanitize=address,undefined',str(p/'t.cpp'),'-o',str(p/'t')],check=True)
        return subprocess.run([str(p/'t')],capture_output=True,text=True)
    r=go(SRC); print(r.stdout,r.stderr[-500:]); assert r.returncode==0
    for a,b in (('!known || pending || !consistent','!known || !consistent'),('!known || pending || !consistent','!known || pending'),('fFrontSurf = fPendingFront;',';'),('gIopAsHead[head].off,','gIopAsHead[0].off,')):
        assert a in SRC; assert go(SRC.replace(a,b)).returncode!=0,'Gegenprobe nicht erkannt: '+a
print('Korrekturen A und B: bestanden, 4 Gegenproben erkannt')
