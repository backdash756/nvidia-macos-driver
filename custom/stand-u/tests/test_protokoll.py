"""Korrektur C: Meldefunktion aus dem echten Quelltext mit echter IOSurface ausfuehren und im Systemlog zuruecklesen."""
import pathlib,subprocess,sys,tempfile,time,os
t=(pathlib.Path(sys.argv[1] if len(sys.argv)>1 else 'src_neu')/'plugin/NVMTLObjects.m').read_text(); i=t.index('static void nvmtl_surface_out_failed('); f=t[i:t.index('\n}\n',i)+3]
S='''#import <Foundation/Foundation.h>
#import <IOSurface/IOSurface.h>
#include <stdatomic.h>
#include <os/log.h>
typedef struct{uint32_t w,h;size_t bpp;}img; @interface NVMTLTexture:NSObject{@public IOSurfaceRef _surf;NSUInteger _plane,_fmt;BOOL _vramOn;img _i;} @end @implementation NVMTLTexture @end
'''+f+'''int main(){@autoreleasepool{NVMTLTexture*r=[NVMTLTexture new];
r->_surf=IOSurfaceCreate((__bridge CFDictionaryRef)@{(id)kIOSurfaceWidth:@64,(id)kIOSurfaceHeight:@32,(id)kIOSurfaceBytesPerElement:@4,(id)kIOSurfacePixelFormat:@(0x42475241)});
r->_i=(img){128,32,4};r->_fmt=80;for(int k=0;k<5000;k++)nvmtl_surface_out_failed(r,"not copyable",1,0,0,0);usleep(200000);}return 0;}'''
with tempfile.TemporaryDirectory() as d:
    (pathlib.Path(d)/'t.m').write_text(S); b=d+'/nvmtl_logtest'
    subprocess.run(['clang','-Wall','-fobjc-arc','-fsanitize=address,undefined',d+'/t.m','-framework','Foundation','-framework','IOSurface','-o',b],check=True)
    subprocess.run([b],check=True); time.sleep(2)
    o=subprocess.run(['/usr/bin/log','show','--last','1m','--style','compact','--predicate','process == "nvmtl_logtest" AND eventMessage CONTAINS "surface-out"'],capture_output=True,text=True).stdout
l=[x for x in o.splitlines() if 'refused:' in x]; print(l[-1]); print(len(l),'Zeilen fuer 5000 Fehler'); assert len(l)==17 and '<private>' not in o and 'image 128x32' in l[0]
