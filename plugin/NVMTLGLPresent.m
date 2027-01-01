// An OpenGL frame reaches the window server only once the GPU has finished it, in every process this plugin loads into.
//
// AppKit hands an OpenGL frame over in -[NSCGLSurface flushRect:]: -[NSIOAccelSurface frontBuffer] copies the surface's
// front buffer into another IOSurface with an OpenGL context of its own, and the copy goes into the layer's image queue
// at once. The copy has only been submitted by then. Nothing between the image queue and the screen waits for our GPU
// work, so with a frame that takes the GPU long the window server showed a copy that was still unwritten: the picture
// that buffer held before (a jump back in time) or part of the new one (Unigine Valley).
// Here flushRect: runs twice. The first pass makes the copy; frontBuffer then answers nil, for which flushRect: returns
// without queueing anything. The second pass queues that copy once the GPU has finished it, on a thread of its own, so
// the app prepares its next frame meanwhile. One copy per surface is outstanding: the next flush waits for it, and so
// does -[NSCGLSurface synchronize] (vsync), which looks at what the image queue holds.
//
// NVMTL_NO_GL_PRESENT_FIX in a process's environment leaves AppKit's own flushRect:. Another image in the process that
// makes the same correction adds the same marker method to NSCGLSurface (NVGLP_MARKER), and only the first installs.

#define NVGLP_MARKER "queuesOpenGLFramesWhenFinished"
enum { NVGLP_TRANSACTION_SYNC = 8 };   // +[CATransaction currentState]: flushRect: then queues into the caller's transaction

// one flushRect: in progress on this thread: making the copy, or queueing copy
struct nvglp_pass { BOOL queueing; __strong IOSurface *copy; };
static _Thread_local struct nvglp_pass *nvglp_pass;

static struct {
    IMP flush, front, synchronize;      // AppKit's own
    unsigned (*transaction_state)(id, SEL);
    Class transaction;
    atomic_bool installed;
} gGLP;

// what a surface has outstanding: idle is taken from a flush's first pass to the end of its second
@interface NVMTLGLPresenter : NSObject { @public dispatch_queue_t queue; dispatch_semaphore_t idle; } @end
@implementation NVMTLGLPresenter
- (instancetype)init {
    if ((self = [super init])) {
        queue = dispatch_queue_create("nvmtl.glpresent", dispatch_queue_attr_make_with_qos_class(DISPATCH_QUEUE_SERIAL, QOS_CLASS_USER_INTERACTIVE, 0));
        idle = dispatch_semaphore_create(1);
    }
    return self;
}
@end

static NVMTLGLPresenter *nvglp_presenter(id surface, BOOL create)
{
    static const void *const key = &key;
    static os_unfair_lock lock = OS_UNFAIR_LOCK_INIT;
    os_unfair_lock_lock(&lock);
    NVMTLGLPresenter *p = objc_getAssociatedObject(surface, key);
    if (!p && create) {
        p = [NVMTLGLPresenter new];
        objc_setAssociatedObject(surface, key, p, OBJC_ASSOCIATION_RETAIN);
    }
    os_unfair_lock_unlock(&lock);
    return p;
}

// the command buffers that still write surface: none once they have finished and published it
static NSArray<NVMTLCommandBuffer *> *nvglp_writers(IOSurface *surface)
{
    NSMutableArray *writers = [NSMutableArray new];
    const unsigned long long sid = IOSurfaceGetID((__bridge IOSurfaceRef)surface);
    @synchronized ([NVMTLCommandBuffer class]) {
        for (id queue in nvmtl_surface_writers.keyEnumerator) {
            NSDictionary *writes = [nvmtl_surface_writers objectForKey:queue];
            for (NSNumber *key in writes) {
                NVMTLCommandBuffer *writer = key.unsignedLongLongValue >> 8 == sid ? ((NVMTLPendingSurfaceWrite *)writes[key])->buffer : nil;
                if (writer) [writers addObject:writer];
            }
        }
    }
    return writers;
}

// self is unretained here: AppKit can raise through this frame, and ARC would not give back a reference it took
static void nvglp_run(__unsafe_unretained id self, SEL cmd, CGRect rect, struct nvglp_pass *pass)
{
    nvglp_pass = pass;
    @try { ((void (*)(__unsafe_unretained id, SEL, CGRect))gGLP.flush)(self, cmd, rect); }
    @finally { nvglp_pass = NULL; }
}

static IOSurface *nvglp_front(id self, SEL cmd)
{
    struct nvglp_pass *pass = nvglp_pass;
    if (pass && pass->queueing) return pass->copy;
    IOSurface *copy = ((IOSurface *(*)(id, SEL))gGLP.front)(self, cmd);
    if (!pass) return copy;
    pass->copy = copy;
    return nil;
}

static void nvglp_flush(id self, SEL cmd, CGRect rect)
{
    NVMTLGLPresenter *p = nvglp_presenter(self, YES);
    dispatch_semaphore_wait(p->idle, DISPATCH_TIME_FOREVER);
    BOOL handed = NO;
    @try {
        struct nvglp_pass pass = { NO, nil };
        nvglp_run(self, cmd, rect, &pass);
        IOSurface *const copy = pass.copy;
        if (!copy) return;   // nothing to show, or a surface AppKit does not copy: done already
        NSArray<NVMTLCommandBuffer *> *const writers = nvglp_writers(copy);
        if (!writers.count || (gGLP.transaction_state(gGLP.transaction, sel_registerName("currentState")) & NVGLP_TRANSACTION_SYNC)) {
            for (NVMTLCommandBuffer *cb in writers) [cb waitUntilCompleted];
            struct nvglp_pass queue = { YES, copy };
            nvglp_run(self, cmd, rect, &queue);
            return;
        }
        [copy incrementUseCount];   // AppKit's pool must not hand it out again before the image queue holds it
        handed = YES;
        dispatch_async(p->queue, ^{ @autoreleasepool {
            for (NVMTLCommandBuffer *cb in writers) [cb waitUntilCompleted];
            struct nvglp_pass queue = { YES, copy };
            // the window can be gone by now; AppKit raises for that, and the frame has nowhere to go
            @try { nvglp_run(self, cmd, rect, &queue); }
            @catch (NSException *e) { nvlog("GL present: a finished frame was dropped (%s)", e.reason.UTF8String ?: "?"); }
            [copy decrementUseCount];
            dispatch_semaphore_signal(p->idle);
        } });
    } @finally {
        if (!handed) dispatch_semaphore_signal(p->idle);
    }
}

static void nvglp_synchronize(id self, SEL cmd)
{
    NVMTLGLPresenter *p = nvglp_presenter(self, NO);
    if (p) {
        dispatch_semaphore_wait(p->idle, DISPATCH_TIME_FOREVER);
        dispatch_semaphore_signal(p->idle);
    }
    ((void (*)(id, SEL))gGLP.synchronize)(self, cmd);
}

static void nvglp_marker(id self, SEL cmd) { (void)self, (void)cmd; }

// once AppKit is loaded and has the three methods with the types this file calls them by
static void nvglp_install(void)
{
    if (atomic_load(&gGLP.installed)) return;
    Class surface = objc_getClass("NSCGLSurface"), accel = objc_getClass("NSIOAccelSurface"), transaction = objc_getClass("CATransaction");
    if (!surface || !accel || !transaction) return;
    if (atomic_exchange(&gGLP.installed, true)) return;
    Method flush = class_getInstanceMethod(surface, sel_registerName("flushRect:"));
    Method synchronize = class_getInstanceMethod(surface, sel_registerName("synchronize"));
    Method front = class_getInstanceMethod(accel, sel_registerName("frontBuffer"));
    Method state = class_getClassMethod(transaction, sel_registerName("currentState"));
    if (!flush || !synchronize || !front || !state || method_getNumberOfArguments(flush) != 3 ||
        method_getNumberOfArguments(front) != 2 || method_getNumberOfArguments(synchronize) != 2) {
        nvlog("GL present: not corrected in %s (NSCGLSurface or NSIOAccelSurface differs)", getprogname());
        return;
    }
    if (!class_addMethod(surface, sel_registerName(NVGLP_MARKER), (IMP)nvglp_marker, "v@:")) {
        nvlog("GL present: already corrected in %s by another image", getprogname());
        return;
    }
    gGLP.transaction = transaction;
    gGLP.transaction_state = (unsigned (*)(id, SEL))method_getImplementation(state);
    // each original is stored before its replacement can run
    gGLP.front = method_getImplementation(front);
    gGLP.synchronize = method_getImplementation(synchronize);
    gGLP.flush = method_getImplementation(flush);
    method_setImplementation(front, (IMP)nvglp_front);
    method_setImplementation(synchronize, (IMP)nvglp_synchronize);
    method_setImplementation(flush, (IMP)nvglp_flush);
    nvlog("GL present: OpenGL frames are queued once the GPU has finished them in %s", getprogname());
}

static void nvglp_image_added(const struct mach_header *header, intptr_t slide)
{
    (void)header, (void)slide;
    nvglp_install();
}

__attribute__((constructor)) static void nvmtl_gl_present_fix(void)
{
    if (getenv("NVMTL_NO_GL_PRESENT_FIX") || (getprogname() && !strcmp(getprogname(), "WindowServer"))) return;
    nvglp_install();
    if (!atomic_load(&gGLP.installed)) _dyld_register_func_for_add_image(nvglp_image_added);
}
