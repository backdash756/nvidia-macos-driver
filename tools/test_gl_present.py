#!/usr/bin/env python3
"""NVMTLGLPresent: an OpenGL frame's copy enters AppKit's image queue only after the GPU has finished it.

Compiles plugin/NVMTLGLPresent.m against stand-ins for AppKit's two classes and the plugin's command buffer."""
import pathlib, subprocess, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]
bad = []
def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"\n     {detail}"))
    if not ok: bad.append(name)
HARNESS = r'''
#import <Foundation/Foundation.h>
#import <IOSurface/IOSurfaceObjC.h>
#import <CoreGraphics/CoreGraphics.h>
#import <objc/runtime.h>
#import <mach-o/dyld.h>
#import <os/lock.h>
#import <stdatomic.h>
#define nvlog(...) ((void)0)
@interface NVMTLCommandBuffer : NSObject { @public dispatch_semaphore_t gpu; atomic_bool done; } - (void)waitUntilCompleted; @end
@interface NVMTLPendingSurfaceWrite : NSObject { @public __weak NVMTLCommandBuffer *buffer; } @end
@implementation NVMTLPendingSurfaceWrite @end
static NSMapTable *nvmtl_surface_writers;
@implementation NVMTLCommandBuffer
- (void)waitUntilCompleted { dispatch_semaphore_wait(gpu, DISPATCH_TIME_FOREVER); dispatch_semaphore_signal(gpu); }
@end
static NVMTLCommandBuffer *latest; static id queueKey; static BOOL copies_finished, gone; static unsigned state;
static atomic_int queued, unfinished, drawn, in_use;
static unsigned transaction_state(id c, SEL s) { (void)c, (void)s; return state; }   // for QuartzCore's CATransaction
@interface NSIOAccelSurface : NSObject @end
@implementation NSIOAccelSurface
- (IOSurface *)frontBuffer {
    IOSurface *s = [[IOSurface alloc] initWithProperties:@{IOSurfacePropertyKeyWidth:@16, IOSurfacePropertyKeyHeight:@16, IOSurfacePropertyKeyBytesPerElement:@4}];
    NVMTLCommandBuffer *cb = [NVMTLCommandBuffer new]; cb->gpu = dispatch_semaphore_create(0); latest = cb; drawn++;
    objc_setAssociatedObject(s, "cb", cb, OBJC_ASSOCIATION_RETAIN);
    if (copies_finished) { atomic_store(&cb->done, true); dispatch_semaphore_signal(cb->gpu); return s; }
    @synchronized ([NVMTLCommandBuffer class]) {
        NVMTLPendingSurfaceWrite *w = [NVMTLPendingSurfaceWrite new]; w->buffer = cb;
        [nvmtl_surface_writers setObject:[@{@((unsigned long long)IOSurfaceGetID((__bridge IOSurfaceRef)s) << 8): w} mutableCopy] forKey:queueKey];
    }
    return s;
}
@end
@interface NSCGLSurface : NSObject { @public NSIOAccelSurface *surface; } @end
@implementation NSCGLSurface
- (void)flushRect:(CGRect)r {
    IOSurface *s = [surface frontBuffer];
    if (!s) return;
    if (gone && !NSThread.isMainThread) [NSException raise:@"gone" format:@"the window is gone"];
    if (s.isInUse) in_use++;
    if (!atomic_load(&((NVMTLCommandBuffer *)objc_getAssociatedObject(s, "cb"))->done)) unfinished++;
    queued++;
}
- (void)synchronize {}
@end
#import "NVMTLGLPresent.m"
static void finish(NVMTLCommandBuffer *cb) { atomic_store(&cb->done, true); dispatch_semaphore_signal(cb->gpu); }
static BOOL soon(atomic_int *v, int want) { for (int i = 0; i < 2000 && atomic_load(v) != want; i++) usleep(1000); return atomic_load(v) == want; }
#define CHECK(name, x) printf("%d %s\n", (x) ? 1 : 0, name)
int main(void) { __weak NSCGLSurface *weak = nil; @autoreleasepool {
    nvmtl_surface_writers = [NSMapTable weakToStrongObjectsMapTable]; queueKey = [NSObject new];
    NSCGLSurface *s = [NSCGLSurface new]; s->surface = [NSIOAccelSurface new]; const CGRect r = CGRectZero;
    gGLP.transaction_state = transaction_state;
    if (getenv("NVMTL_NO_GL_PRESENT_FIX")) { [s flushRect:r]; CHECK("the switch leaves AppKit's own hand-over", queued == 1 && unfinished == 1); return 0; }
    [s flushRect:r]; usleep(20000);
    CHECK("flushRect: returns while the GPU works, and nothing is queued yet", drawn == 1 && queued == 0);
    NVMTLCommandBuffer *first = latest;
    dispatch_semaphore_t second = dispatch_semaphore_create(0), synced = dispatch_semaphore_create(0);
    dispatch_async(dispatch_get_global_queue(0, 0), ^{ [s synchronize]; dispatch_semaphore_signal(synced); });
    CHECK("synchronize waits for the outstanding copy", dispatch_semaphore_wait(synced, dispatch_time(0, 50000000)) != 0);
    dispatch_async(dispatch_get_global_queue(0, 0), ^{ [s flushRect:r]; dispatch_semaphore_signal(second); });
    usleep(50000); CHECK("one copy per surface is outstanding", drawn == 1);
    finish(first); CHECK("the finished copy is queued, still held against reuse", soon(&queued, 1) && unfinished == 0 && in_use == 1);
    dispatch_semaphore_wait(second, DISPATCH_TIME_FOREVER); dispatch_semaphore_wait(synced, DISPATCH_TIME_FOREVER);
    CHECK("the next frame goes on after it", drawn == 2 && queued == 1);
    NSCGLSurface *other = [NSCGLSurface new]; other->surface = [NSIOAccelSurface new]; NVMTLCommandBuffer *mine = latest;
    [other flushRect:r]; finish(latest); CHECK("another surface does not wait for this one", soon(&queued, 2));
    finish(mine); CHECK("both are queued finished", soon(&queued, 3) && unfinished == 0);
    [s synchronize]; copies_finished = YES; const int before = queued; [s flushRect:r];
    CHECK("a finished copy is queued at once", queued == before + 1);
    copies_finished = NO; state = 8;
    dispatch_async(dispatch_get_global_queue(0, 0), ^{ while (drawn != 5) usleep(1000); usleep(20000); finish(latest); });
    [s flushRect:r]; CHECK("inside a synchronous transaction the caller's thread queues it, finished", queued == before + 2 && unfinished == 0);
    state = 0; gone = YES; [s flushRect:r]; finish(latest); [s synchronize];
    CHECK("a window that is gone drops the frame", queued == before + 2);
    gone = NO; [s flushRect:r]; finish(latest); CHECK("and the next flush works", soon(&queued, before + 3) && unfinished == 0);
    weak = s; [s synchronize];
} usleep(50000); CHECK("nothing keeps the surface", weak == nil); return 0; }
'''
with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d); (d / "h.m").write_text(HARNESS); exe = d / "h"
    cc = subprocess.run(["xcrun", "clang", "-arch", "x86_64", "-fobjc-arc", "-O1", "-Wall", "-Werror", "-I", str(ROOT / "plugin"), str(d / "h.m"), "-framework", "Foundation", "-framework", "IOSurface", "-framework", "CoreGraphics", "-framework", "QuartzCore", "-o", str(exe)], capture_output=True, text=True)
    check("NVMTLGLPresent.m compiles without a warning", cc.returncode == 0, cc.stderr[:800])
    if cc.returncode: sys.exit(1)
    for env, want in (({}, 12), ({"NVMTL_NO_GL_PRESENT_FIX": "1"}, 1)):
        try: r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=15, env=env)
        except subprocess.TimeoutExpired: check("the harness does not hang", False); continue
        lines = [l.split(" ", 1) for l in r.stdout.splitlines()]
        for ok, name in lines: check(name, ok == "1")
        check(f"the harness ran to its end ({want} checks)", r.returncode == 0 and len(lines) == want, f"{r.returncode} {len(lines)} {r.stderr[:300]}")
device = (ROOT / "plugin/NVMTLDevice.m").read_text()
check("the plugin includes it after the surface writer table", 0 < device.find('#import "NVMTLObjects.m"') < device.find('#import "NVMTLGLPresent.m"'))
print("FAILED: " + ", ".join(bad) if bad else "all ok"); sys.exit(bool(bad))
