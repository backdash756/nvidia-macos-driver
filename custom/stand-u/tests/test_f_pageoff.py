"""Korrektur F: das echte nvrm_pageoff.c gegen nachgebildeten RM mit IOMMU, Kopiermaschine und verzoegertem Abschluss.
Kopien werden erst beim Abschluss ausgefuehrt und muessen dann noch eine gueltige Abbildung finden."""
import pathlib,re,subprocess,sys,tempfile
from concurrent.futures import ThreadPoolExecutor
R=pathlib.Path(sys.argv[1] if len(sys.argv)>1 else 'src_neu3').resolve()/'kexts/NVRM'
src=(R/'nvrm_pageoff.c').read_text(); i=src.index('#include "nvrm_pageoff_lifecycle.h"'); body=src[i:]
body=body.replace('#define NVRM_SS_KERNEL_ABI 1\n#include "nvrm_surfshare_abi.h"\n','')
MOCK=r'''
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
typedef uint64_t NvU64; typedef uint32_t NvU32; typedef uint8_t NvBool; typedef uint32_t NvHandle; typedef int NV_STATUS; typedef NvU64 RmPhysAddr;
#define NV_TRUE 1
#define NV_FALSE 0
#define NV_U32_MAX 0xffffffffu
#define NV_U64_MAX (~0ULL)
#define NV_MIN(a,b) ((a)<(b)?(a):(b))
enum{NV_OK=0,NV_ERR_INVALID_STATE=1,NV_ERR_BUSY_RETRY,NV_ERR_INVALID_ARGUMENT,NV_ERR_NO_MEMORY,NV_ERR_GENERIC,NV_ERR_INVALID_ADDRESS,NV_ERR_TIMEOUT=0x65};
#define RM_PAGE_SIZE 4096u
enum{NVRM_SS_DMA_LIFETIME_SAFE=1,NVRM_SS_DMA_LIFETIME_ACK=2};
enum{ADDR_SYSMEM=1,NV_MEMORY_CACHED=1,MEMDESC_FLAGS_NONE=0,AT_GPU=0,NV0050_CTRL_MEMSET_FLAGS_ASYNC=1,NVOS30_FLAGS_IDLE_PUSH_BUFFER=1,NVOS30_FLAGS_IDLE_CE0=2};
#define DRF_DEF(a,b,c,d) 0u
#define DRF_NUM(a,b,c,d) ((NvU32)(d))
typedef struct{NvU32 iovaspaceId;} BusInfo; typedef struct nv_state{struct OBJGPU*gpu;void*slot;} nv_state_t;
typedef struct{NvU64*iovaArray;} IOVAMAPPING,*PIOVAMAPPING;
typedef struct MD{int refs;NvBool contig,isSrc;NvU64 size,count;NvU64*pte;IOVAMAPPING map;NvBool mapped;void*priv;} MEMORY_DESCRIPTOR;
typedef struct{NvHandle hClient;NvU32 deviceId,channelId,ceId;} OBJCHANNEL;
typedef struct OBJGPU{nv_state_t*pOsGpuInfo;BusInfo*busInfoP;BusInfo busInfo;struct MM*mm;} OBJGPU;
typedef struct{OBJGPU*pGpu;OBJCHANNEL*pChannel;NvU64 lastSubmittedPayload;} CeUtils; typedef struct MM{CeUtils*pCeUtils;} MemoryManager;
typedef struct{MEMORY_DESCRIPTOR*pMemDesc;} Memory; typedef struct{int x;} RsClient; typedef struct{int x;} THREAD_STATE_NODE; typedef int nvidia_stack_t;
typedef struct{MEMORY_DESCRIPTOR*pDstMemDesc,*pSrcMemDesc;NvU64 srcOffset,dstOffset,length,submittedWorkId;NvU32 flags;} CEUTILS_MEMCOPY_PARAMS;
#define GPU_GET_MEMORY_MANAGER(g) ((g)->mm)
#define GPU_GET_KERNEL_FIFO(g) NULL
#define IS_GSP_CLIENT(g) 1
#define IS_VIRTUAL(g) 0
#define NV_GET_NV_PRIV_PGPU(n) ((n)->gpu)
#define NV_ENTER_RM_RUNTIME(a,b) ((void)(a),(void)(b=0))
#define NV_EXIT_RM_RUNTIME(a,b) ((void)0)
enum{THREAD_STATE_FLAGS_NONE,API_LOCK_FLAGS_NONE,RM_LOCK_MODULES_OSAPI,GPUS_LOCK_FLAGS_NONE}; static int g_resServ;
#define threadStateInit(a,b) ((void)(a))
#define threadStateFree(a,b) ((void)(a))
#define rmapiLockAcquire(a,b) NV_OK
#define rmapiLockRelease() ((void)0)
#define rmDeviceGpuLocksAcquire(a,b,c) NV_OK
#define rmDeviceGpuLocksRelease(a,b,c) ((void)0)
#define osGetMonotonicTimeNs() 0ull
#define portMemAllocNonPaged(n) pAlloc(n)
#define portMemSet memset
#define portMemFree pFree
/* ---- Welt */
#define PG 64
enum{IOVA0=0x80000000ull};
static int live,mdFail,mdN,heap; static NvBool remapOn; static NvU32 iovaMode; static int dmaReleased,adopted,maps; static long steps,stepsPerPoll; static int submitFailAt,submits;
static unsigned char vram[PG*4096],host[PG*4096*2]; static NvU64 iommu[4*PG]; /* iova-Seite -> Hostseite+1 */
typedef struct{NvU64 s,d,n,pay;NvBool dev;} Job; static Job jobs[256]; static int nj,done; static NvU64 completed; static int fault;
static void*pAlloc(size_t n){heap++;void*p=malloc(n);memset(p,0xee,n);return p;} static void pFree(void*p){heap--;free(p);}
static NvBool nv_requires_dma_remap(nv_state_t*n){return remapOn;}
static NV_STATUS memdescCreate(MEMORY_DESCRIPTOR**o,OBJGPU*g,NvU64 sz,NvU64 al,NvBool contig,int as,int c,NvU64 f){ if(mdFail&&++mdN==mdFail)return NV_ERR_NO_MEMORY;
 MEMORY_DESCRIPTOR*m=calloc(1,sizeof*m);m->refs=1;m->contig=contig;m->size=sz;m->count=(sz+4095)/4096;m->pte=calloc(contig?1:m->count,8);live++;*o=m;return NV_OK;}
static void memdescDescribe(MEMORY_DESCRIPTOR*m,int as,NvU64 b,NvU64 sz){assert(m->contig&&sz==m->size);m->pte[0]=b;}
static void memdescFillPages(MEMORY_DESCRIPTOR*m,NvU32 o,NvU64*p,NvU32 n,NvU64 ps){assert(!m->contig&&n==m->count);memcpy(m->pte,p,n*8);}
static void memdescSetMemData(MEMORY_DESCRIPTOR*m,void*p,void*cb){m->priv=p;}
static NvU64 hostOf(MEMORY_DESCRIPTOR*m,NvU64 i){return m->contig?m->pte[0]+i*4096:m->pte[i];}
static NV_STATUS memdescMapIommu(MEMORY_DESCRIPTOR*m,NvU32 id){ assert(m->priv); if(!remapOn)return NV_OK; NvU64 n=m->count;
 NvU64*a=calloc(n,8); NvU64 v=0; for(NvU64 i=0;i<n;i++){ a[i]=IOVA0+v*4096; v++; if(iovaMode==1&&(i==9||i==20))v+=3; if(iovaMode==2&&i%2==1)v++; if(iovaMode==3)v++; if(iovaMode==4&&i%3==2)v++; }
 if(m->contig&&iovaMode){free(a);return NV_ERR_INVALID_ADDRESS;}
 for(NvU64 i=0;i<n;i++)iommu[(a[i]-IOVA0)/4096]=hostOf(m,i)/4096+1; m->map.iovaArray=a;m->mapped=1;maps++;return NV_OK;}
static PIOVAMAPPING memdescGetIommuMap(MEMORY_DESCRIPTOR*m,NvU32 id){return m->mapped?&m->map:NULL;}
static NvBool memdescGetContiguity(MEMORY_DESCRIPTOR*m,int at){return m->contig;}
static NvU64 memdescGetSize(MEMORY_DESCRIPTOR*m){return m->size;} static void memdescAddRef(MEMORY_DESCRIPTOR*m){m->refs++;}
static void memdescDestroy(MEMORY_DESCRIPTOR*m){ if(!m)return; assert(m->refs>0); if(--m->refs)return; if(m->mapped){assert(!dmaReleased);for(NvU64 i=0;i<m->count;i++)iommu[(m->map.iovaArray[i]-IOVA0)/4096]=0;free(m->map.iovaArray);maps--;} free(m->pte);free(m);live--; }
static void run(int k){ Job*j=&jobs[k]; for(NvU64 i=0;i<j->n;i++){ NvU64 d=j->d+i; if(j->dev){ if(d<IOVA0||(d-IOVA0)/4096>=4*PG||!iommu[(d-IOVA0)/4096]){fault=1;continue;} d=(iommu[(d-IOVA0)/4096]-1)*4096+d%4096; } if(d>=sizeof host){fault=1;continue;} host[d]=vram[j->s+i]; } completed=j->pay; }
static NvU64 ceutilsUpdateProgress(CeUtils*c){ for(long q=0;q<stepsPerPoll&&done<nj;q++)run(done++); return completed; }
static NV_STATUS ceutilsMemcopy(CeUtils*c,CEUTILS_MEMCOPY_PARAMS*p){ MEMORY_DESCRIPTOR*d=p->pDstMemDesc; if(!p->length||p->length+p->dstOffset>d->size||p->srcOffset+p->length>p->pSrcMemDesc->size)return NV_ERR_INVALID_ARGUMENT;
 c->lastSubmittedPayload++; NvU64*a=d->mapped?d->map.iovaArray:d->pte; NvU64 left=p->length,s=p->srcOffset,o=0;
 while(left){ if(submitFailAt&&++submits==submitFailAt)return NV_ERR_GENERIC; NvU64 n=d->contig?left:NV_MIN(left,4096-o%4096); jobs[nj++]=(Job){s,d->contig?a[0]+o:a[o/4096]+o%4096,n,left==n?c->lastSubmittedPayload:completed,remapOn}; 
  if(left!=n)jobs[nj-1].pay=c->lastSubmittedPayload-1; left-=n;s+=n;o+=n; }
 p->submittedWorkId=c->lastSubmittedPayload; return NV_OK; }
static NV_STATUS kfifoIdleChannelsPerDevice_HAL(OBJGPU*g,void*k,NvHandle*a,NvHandle*b,NvHandle*c,NvU32 n,NvU32 f,NvU32 t){return done==nj?NV_OK:NV_ERR_BUSY_RETRY;}
static void osDelayUs(int u){} static Memory gMem; static RsClient gCl;
static NV_STATUS serverGetClientUnderLock(int*s,NvU32 h,RsClient**o){*o=&gCl;return NV_OK;} static NV_STATUS memGetByHandle(RsClient*c,NvU32 h,Memory**o){*o=&gMem;return NV_OK;}
static NV_STATUS memmgrInitCeUtils(MemoryManager*m,int a,int b){return NV_ERR_GENERIC;}
void*nv_dma_pageoff_get(nv_state_t*n){return n->slot;} NvBool nv_dma_pageoff_attach(nv_state_t*n,void*r){if(n->slot)return 0;n->slot=r;return 1;}
void nv_dma_pageoff_detach(nv_state_t*n,void*r){if(n->slot==r)n->slot=0;} void nv_dma_pageoff_release(void*r){if(r==(void*)0x78)return;/* eigener Auftrag, nie angenommen */ if(r){assert(!maps);dmaReleased++;}} NvBool nv_dma_pageoff_adopt(void*r){adopted++;return 1;}
'''
MAIN=r'''
static OBJGPU gpu; static nv_state_t nv; static MemoryManager mm; static CeUtils ce; static OBJCHANNEL ch;
static NvU64 pages[PG];
static void neu(NvBool remap,NvU32 mode,NvU64 len,int phys){ assert(!live&&!heap&&!maps); memset(iommu,0,sizeof iommu);memset(host,0,sizeof host); nj=done=fault=dmaReleased=adopted=mdN=mdFail=submits=submitFailAt=0;completed=0;stepsPerPoll=1;remapOn=remap;iovaMode=mode;
 for(size_t i=0;i<sizeof vram;i++)vram[i]=(unsigned char)(i*31+i/4096+1); for(int i=0;i<PG;i++)pages[i]=4096ull*(phys==0?(unsigned)((i*37)%PG)*2u:phys==1?(unsigned)i:(unsigned)(i+(i/16)*2));
 memset(&gpu,0,sizeof gpu);gpu.pOsGpuInfo=&nv;gpu.mm=&mm;nv.gpu=&gpu;nv.slot=0;mm.pCeUtils=&ce;ce.pGpu=&gpu;ce.pChannel=&ch;ch.ceId=2;ce.lastSubmittedPayload=0;
 memdescCreate(&gMem.pMemDesc,&gpu,sizeof vram,0,1,2,1,0);mdN=0;nvrm_pageoff_coalesced=nvrm_pageoff_perpage=0;}
static void*dma=(void*)0x77; static NV_STATUS los(NvU64 len,NvU32*ack){NvU64 us;return nvrm_ce_copy_to_pages(&nv,1,2,pages,(len+4095)/4096,len,&us,dma,ack);}
static void pruefe(NvU64 len){ assert(!fault); for(NvU64 i=0;i<len;i++)assert(host[pages[i/4096]+i%4096]==vram[i]); NvU64 summe=0; for(size_t i=0;i<sizeof host;i++)summe+=host[i]!=0; NvU64 soll=0; for(NvU64 i=0;i<len;i++)soll+=vram[i]!=0; assert(summe==soll); }
static void ende(void){ assert(!nv.slot&&dmaReleased==1&&!maps&&live==1&&!heap); memdescDestroy(gMem.pMemDesc); }
int main(void){ NvU32 ack; const NvU64 L[]={PG*4096ull,PG*4096ull-1000,4096*2,4096,100};
 /* soll: Zahl der Auftraege an die Kopiermaschine, je IOVA-Form */
 for(int l=0;l<5;l++){ const NvU64 n=(L[l]+4095)/4096;
  neu(1,0,L[l],0);assert(los(L[l],&ack)==NV_OK&&ack==NVRM_SS_DMA_LIFETIME_SAFE);assert(nj==1);pruefe(L[l]);assert(nvrm_pageoff_coalesced==(n>1)&&nvrm_pageoff_perpage==(n<=1));ende(); }
 neu(1,1,L[0],0);assert(los(L[0],&ack)==NV_OK&&nj==3&&nvrm_pageoff_last_runs==3);pruefe(L[0]);ende();
 neu(1,1,L[1],0);assert(los(L[1],&ack)==NV_OK&&nj==3);pruefe(L[1]);ende();
 neu(1,2,L[0],0);assert(los(L[0],&ack)==NV_OK&&nj==PG&&nvrm_pageoff_perpage==1);pruefe(L[0]);ende();          /* 32 Laeufe: zu viele */
 neu(1,4,45*4096,0);assert(los(45*4096,&ack)==NV_OK&&nj==15);pruefe(45*4096);ende();                            /* 15 Laeufe */
 neu(1,4,49*4096,0);assert(los(49*4096,&ack)==NV_OK&&nj==49);pruefe(49*4096);ende();                            /* 17 Laeufe */
 neu(1,3,L[0],0);assert(los(L[0],&ack)==NV_OK&&nj==PG);pruefe(L[0]);ende();
 neu(1,3,4*4096,0);assert(los(4*4096,&ack)==NV_OK&&nj==4&&nvrm_pageoff_perpage==1);pruefe(4*4096);ende();                 /* kein Gewinn: unveraendert */
 neu(1,0,L[0],1);assert(los(L[0],&ack)==NV_OK&&nj==1);pruefe(L[0]);ende();                                      /* Hostseiten zusammenhaengend */
 neu(1,1,L[0],1);assert(los(L[0],&ack)==NV_OK&&nj==3);pruefe(L[0]);ende();                                      /* ... Mapper liefert trotzdem Stuecke */
 /* ohne IOMMU wie bisher */
 neu(0,0,L[0],0);assert(los(L[0],&ack)==NV_OK&&nj==PG&&nvrm_pageoff_perpage==1);pruefe(L[0]);ende();
 neu(0,0,L[0],2);assert(los(L[0],&ack)==NV_OK&&nj==4&&nvrm_pageoff_coalesced==1);pruefe(L[0]);ende();
 /* Fehler beim Anlegen: je Lauf-Deskriptor; die Kopie gelingt dann seitenweise */
 for(int f=1;f<=4;f++){ neu(1,1,L[0],0);mdFail=f;NV_STATUS s=los(L[0],&ack); if(f==1)assert(s==NV_ERR_NO_MEMORY&&nj==0); else{assert(s==NV_OK&&nj==PG&&nvrm_pageoff_perpage==1);pruefe(L[0]);} ende(); }
 /* Abschluss bleibt aus: Abbildung und Seiten bleiben, bis der Poll ihn sieht */
 neu(1,1,L[0],0);stepsPerPoll=0;assert(los(L[0],&ack)==NV_ERR_TIMEOUT&&ack==NVRM_SS_DMA_LIFETIME_ACK&&adopted==1&&nv.slot&&maps==1&&!dmaReleased);
 assert(nvrm_pageoff_poll(&nv));dma=(void*)0x78;assert(los(L[0],&ack)==NV_ERR_BUSY_RETRY);dma=(void*)0x77;assert(!dmaReleased&&maps==1);stepsPerPoll=10;assert(!nvrm_pageoff_poll(&nv));pruefe(L[0]);ende();
 /* zweiter Lauf laesst sich nicht absenden: der erste laeuft noch, nichts wird vorher freigegeben */
 neu(1,1,L[0],0);submitFailAt=2;assert(los(L[0],&ack)!=NV_OK);stepsPerPoll=10;if(nv.slot)nvrm_pageoff_poll(&nv);assert(!fault&&done==nj);ende();
 puts("OK");return 0; }
'''
G=[('if (transfer->mapped) memdescDestroy(transfer->mapped);   // after the ranges that name its addresses\n',''),('transfer->mapped = mapped;','memdescDestroy(mapped);'),
   ('if (!runs || runs > pageCount / 2)','if (!runs)') ,('NV_MIN(pages * RM_PAGE_SIZE, length - offset)','(pages * RM_PAGE_SIZE)'),('        i += pages;\n    }\n    if (offset','        i += 1;\n    }\n    if (offset'),
   ('        for (NvU32 r = 0; r < made; r++) memdescDestroy(ranges[r].descriptor);\n',''),('transfer->rangeCount = made;',''),('rangeCount = transfer->rangeCount;\n    if','if'),
   ('remap ? NVRM_PAGEOFF_MAX_IOVA_RUNS : rangeCount;','rangeCount;'),('remap && _pageoffCoalesceMapped(gpu, transfer, pageCount, length)','NV_FALSE')]
with tempfile.TemporaryDirectory() as d:
    def go(a):
        n,b=a; c=pathlib.Path(d)/f't{n}.c'; c.write_text(MOCK+b+MAIN)
        subprocess.run(['clang','-std=gnu11','-w','-g','-fsanitize=address,undefined','-fno-sanitize-recover=all','-I',str(R),str(c),'-o',str(c)+'.x'],check=True)
        try: return subprocess.run([str(c)+'.x'],capture_output=True,text=True,timeout=40)
        except subprocess.TimeoutExpired: return None
    for a,b in G: assert body.count(a)==1,a
    with ThreadPoolExecutor(6) as ex: rs=list(ex.map(go,[(0,body)]+[(k+1,body.replace(a,b)) for k,(a,b) in enumerate(G)]))
    print(rs[0].stdout.strip(),rs[0].stderr[-2500:]); assert rs[0].returncode==0
    for (a,_),r in zip(G,rs[1:]):
        if r is not None and r.returncode==0: print('GEGENPROBE NICHT ERKANNT:',a[:80]); sys.exit(1)
print(f'F: bestanden, {len(G)} Gegenproben erkannt')
