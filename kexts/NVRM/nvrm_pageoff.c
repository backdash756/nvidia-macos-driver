/*
 * NullMoth NVIDIA driver for macOS
 * Copyright (c) 2026 NullMoth Systems.
 * SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
 */

#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wsign-conversion"
#pragma clang diagnostic ignored "-Wimplicit-int-conversion"
#pragma clang diagnostic ignored "-Wshorten-64-to-32"
#include <nv.h>
#include <nv-priv.h>
#include <os/os.h>
#include <osapi.h>
#include "gpu/gpu.h"
#include <core/thread_state.h>
#include <core/locks.h>
#include <mem_mgr/mem.h>
#include "kernel/gpu/mem_mgr/mem_mgr.h"
#include "kernel/gpu/mem_mgr/ce_utils.h"
#include "kernel/gpu/fifo/kernel_fifo.h"
#include "ctrl/ctrl0050.h"
#include "rmapi/rs_utils.h"
#include "resserv/rs_server.h"
#include "resserv/rs_client.h"
#pragma clang diagnostic pop
#include "nvrm_pageoff_lifecycle.h"
#include "nvrm_pageoff_runs.h"
#define NVRM_SS_KERNEL_ABI 1
#include "nvrm_surfshare_abi.h"

extern void *nv_dma_pageoff_get(nv_state_t *nv);
extern NvBool nv_dma_pageoff_attach(nv_state_t *nv, void *record);
extern void nv_dma_pageoff_detach(nv_state_t *nv, void *record);
extern void nv_dma_pageoff_release(void *record);
extern NvBool nv_dma_pageoff_adopt(void *record);

NV_STATUS nvrm_ce_copy_to_pages(nv_state_t *nv, NvU32 hClient, NvU32 hMemory,
                               const NvU64 *pages, NvU64 pageCount, NvU64 length,
                               NvU64 *pUsec, void *dmaPrivate, NvU32 *lifetimeAck);
NvBool nvrm_pageoff_poll(nv_state_t *nv);
void nvrm_pageoff_ce_retiring(CeUtils *ce);
void nvrm_pageoff_ce_retired(CeUtils *ce);
void nvrm_pageoff_channel_release_report(OBJGPU *gpu, NvHandle client, NvHandle channel, NvBool confirmed);

volatile NvU64 nvrm_pageoff_last_runs, nvrm_pageoff_last_pages, nvrm_pageoff_coalesced, nvrm_pageoff_perpage;

typedef struct {
    MEMORY_DESCRIPTOR *descriptor;
    NvU64 sourceOffset;
    NvU64 length;
} NvrmPageoffRange;

typedef struct {
    nv_state_t *nv;
    CeUtils *ce;
    NvHandle client;
    NvHandle channel;
    MEMORY_DESCRIPTOR *source;
    MEMORY_DESCRIPTOR *mapped;      // owns the IOMMU mapping when ranges[] only name its device addresses
    void *dmaPrivate;
    NvU64 target;
    NvU32 rangeCount;
    NvBool attempted;
    NvBool channelGone;
    NvBool channelReleased;
    NvBool executing;
    NvrmPageoffRange ranges[];
} NvrmPageoffTransfer;

// Called with the relevant RM GPU lock held. Each GPU owns at most one
// outstanding transaction. Source VRAM, destination descriptors and the
// independent prepared pin are all retained together until proven safe.
static void _pageoffDestroy(NvrmPageoffTransfer *transfer)
{
    nv_dma_pageoff_detach(transfer->nv, transfer);
    for (NvU32 i = 0; i < transfer->rangeCount; i++)
        if (transfer->ranges[i].descriptor) memdescDestroy(transfer->ranges[i].descriptor);
    if (transfer->mapped) memdescDestroy(transfer->mapped);   // after the ranges that name its addresses
    memdescDestroy(transfer->source);
    nv_dma_pageoff_release(transfer->dmaPrivate);
    portMemFree(transfer);
}

static NvrmPageoffTransfer *_pageoffGet(OBJGPU *gpu)
{
    if (!gpu) return NULL;
    return (NvrmPageoffTransfer *)nv_dma_pageoff_get(gpu->pOsGpuInfo);
}

// Use only the exact live channel and its native 64-bit completion epoch.
// A partial submission may have advanced lastSubmittedPayload without
// scheduling its final semaphore. For CE indices represented by NVOS30,
// an explicit successful GSP query for both pushbuffer and CE idle is a
// second proof; never treat an unsupported/busy query as idle.
static NvBool _pageoffIdle(CeUtils *ce)
{
    OBJGPU *gpu = ce->pGpu;
    OBJCHANNEL *channel = ce->pChannel;
    if (!channel || !IS_GSP_CLIENT(gpu) || channel->ceId > 5) return NV_FALSE;
    NvHandle clients = channel->hClient, devices = channel->deviceId, channels = channel->channelId;
    const NvU32 idle = (NvU32)NVOS30_FLAGS_IDLE_PUSH_BUFFER | ((NvU32)NVOS30_FLAGS_IDLE_CE0 << channel->ceId);
    const NvU32 flags = DRF_DEF(OS30, _FLAGS, _BEHAVIOR, _QUERY) |
                        DRF_DEF(OS30, _FLAGS, _CHANNEL, _SINGLE) |
                        DRF_NUM(OS30, _FLAGS, _IDLE, idle);
    return kfifoIdleChannelsPerDevice_HAL(gpu, GPU_GET_KERNEL_FIFO(gpu), &clients, &devices,
                                          &channels, 1, flags, 0) == NV_OK;
}

typedef enum { PAGEOFF_PENDING, PAGEOFF_RETIRED_FENCE, PAGEOFF_RETIRED_QUIESCENT } NvrmPageoffRetire;

static NvrmPageoffRetire _pageoffTryRetire(NvrmPageoffTransfer *transfer, CeUtils *current, NvBool allowIdle)
{
    // Native RPCs can service completion events on the calling thread. The
    // hooks may record release evidence, but must not destroy this record
    // while we still hold the pointer.
    if (transfer->executing) return PAGEOFF_PENDING;
    transfer->executing = NV_TRUE;
    const NvBool live = !transfer->channelGone && current && transfer->ce == current && current->pChannel;
    NvU64 completed = 0, submitted = 0;
    NvBool idle = NV_FALSE;
    if (live) {
        completed = ceutilsUpdateProgress(current);
        submitted = current->lastSubmittedPayload;
        if (allowIdle && transfer->attempted && !nvrm_pageoff_payload_done(transfer->target, completed, submitted))
            idle = _pageoffIdle(current) && !transfer->channelGone;
    }
    if (!nvrm_pageoff_can_retire(transfer->attempted, live, transfer->target, completed,
                                submitted, idle, transfer->channelReleased)) {
        transfer->executing = NV_FALSE;
        return PAGEOFF_PENDING;
    }
    // Idle or terminal channel release proves memory safety, but only the
    // expected semaphore proves that the requested copy itself finished.
    const NvBool fence = live && nvrm_pageoff_payload_done(transfer->target, completed, submitted);
    _pageoffDestroy(transfer);
    return fence ? PAGEOFF_RETIRED_FENCE : PAGEOFF_RETIRED_QUIESCENT;
}

// These hooks run from RM's real CE/channel lifetime boundaries. The channel
// report never destroys RM objects recursively inside KernelChannel::destruct.
// A failed firmware free invalidates the channel identity without proving idle.
void nvrm_pageoff_ce_retiring(CeUtils *ce)
{
    NvrmPageoffTransfer *transfer = _pageoffGet(ce->pGpu);
    if (transfer && !transfer->executing && transfer->ce == ce) _pageoffTryRetire(transfer, ce, NV_TRUE);
}

void nvrm_pageoff_channel_release_report(OBJGPU *gpu, NvHandle client, NvHandle channel, NvBool confirmed)
{
    NvrmPageoffTransfer *transfer = _pageoffGet(gpu);
    if (!transfer || transfer->channelGone || transfer->client != client || transfer->channel != channel) return;
    transfer->channelGone = NV_TRUE;
    transfer->channelReleased = confirmed && !IS_VIRTUAL(gpu);
}

void nvrm_pageoff_ce_retired(CeUtils *ce)
{
    NvrmPageoffTransfer *transfer = _pageoffGet(ce->pGpu);
    if (!transfer || transfer->ce != ce) return;
    transfer->channelGone = NV_TRUE;
    if (transfer->executing || _pageoffTryRetire(transfer, NULL, NV_FALSE) == PAGEOFF_PENDING) {
        // Channel and CE addresses can be reused. Keep the bounded quarantine,
        // but never poll or infer completion from a new object at that address.
        transfer->ce = NULL;
    }
}

static NV_STATUS _pageoffMakeRange(OBJGPU *gpu, NvrmPageoffRange *range,
                                   const NvU64 *pages, NvU64 count, NvU64 offset,
                                   NvU64 copyBytes, NvBool contiguous, NvBool remap,
                                   void *dmaPrivate)
{
    const NvU64 descriptorBytes = remap || !contiguous ? count * RM_PAGE_SIZE : copyBytes;
    NV_STATUS status = memdescCreate(&range->descriptor, gpu, descriptorBytes, 0, contiguous,
                                     ADDR_SYSMEM, NV_MEMORY_CACHED, MEMDESC_FLAGS_NONE);
    if (status != NV_OK) return status;
    if (contiguous) memdescDescribe(range->descriptor, ADDR_SYSMEM, pages[0], descriptorBytes);
    else memdescFillPages(range->descriptor, 0, (NvU64 *)pages, (NvU32)count, RM_PAGE_SIZE);
    range->sourceOffset = offset;
    range->length = copyBytes;
    if (!remap) return NV_OK;
    memdescSetMemData(range->descriptor, dmaPrivate, NULL);
    status = memdescMapIommu(range->descriptor, gpu->busInfo.iovaspaceId);
    if (status == NV_OK && !memdescGetIommuMap(range->descriptor, gpu->busInfo.iovaspaceId)) return NV_ERR_INVALID_STATE;
    return status;
}

// Behind an IOMMU the surface's pages are scattered in host memory but the mapper gives the GPU one range of device
// addresses (or a few). RM copies a non-contiguous descriptor page by page, 8100 submissions for a 4K surface, so name
// each run of device addresses with a contiguous descriptor of its own. These carry no IOMMU mapping: RM then uses the
// address in them as it is. The mapped descriptor stays alive in transfer->mapped until the copy is proven done.
// Any failure leaves the transfer as it was, which is the page by page copy. Nothing has been submitted yet.
static NvBool _pageoffCoalesceMapped(OBJGPU *gpu, NvrmPageoffTransfer *transfer, NvU64 pageCount, NvU64 length)
{
    MEMORY_DESCRIPTOR *mapped = transfer->ranges[0].descriptor;
    PIOVAMAPPING map = memdescGetIommuMap(mapped, gpu->busInfo.iovaspaceId);
    if (!map || pageCount < 2 || memdescGetContiguity(mapped, AT_GPU)) return NV_FALSE;
    const unsigned long long *iova = (const unsigned long long *)map->iovaArray;
    const NvU32 runs = nvrm_pageoff_count_runs(iova, pageCount, RM_PAGE_SIZE, NVRM_PAGEOFF_MAX_IOVA_RUNS);
    if (!runs || runs > pageCount / 2) return NV_FALSE;
    NvrmPageoffRange ranges[NVRM_PAGEOFF_MAX_IOVA_RUNS];
    portMemSet(ranges, 0, sizeof ranges);
    NvU32 made = 0;
    NvU64 offset = 0;
    for (NvU64 i = 0; offset < length && made < runs; ) {
        const NvU64 pages = nvrm_pageoff_run_length(iova, pageCount, i, RM_PAGE_SIZE);
        const NvU64 bytes = NV_MIN(pages * RM_PAGE_SIZE, length - offset);
        if (_pageoffMakeRange(gpu, &ranges[made], (const NvU64 *)&iova[i], pages, offset, bytes,
                              NV_TRUE, NV_FALSE, transfer->dmaPrivate) != NV_OK) break;
        made++;
        offset += bytes;
        i += pages;
    }
    if (offset != length) {
        for (NvU32 r = 0; r < made; r++) memdescDestroy(ranges[r].descriptor);
        return NV_FALSE;
    }
    transfer->mapped = mapped;
    for (NvU32 r = 0; r < made; r++) transfer->ranges[r] = ranges[r];
    transfer->rangeCount = made;
    nvrm_pageoff_last_runs = made;
    return NV_TRUE;
}

static NV_STATUS _pageoffCopyLocked(nv_state_t *nv, OBJGPU *gpu, NvU32 hClient, NvU32 hMemory,
                                    const NvU64 *pages, NvU64 pageCount, NvU64 length, void **dmaPrivate, NvU32 *lifetimeAck)
{
    MemoryManager *manager = GPU_GET_MEMORY_MANAGER(gpu);
    RsClient *client = NULL;
    Memory *memory = NULL;
    NV_STATUS status;
    if (!manager) return NV_ERR_INVALID_STATE;

    NvrmPageoffTransfer *pending = _pageoffGet(gpu);
    if (pending && (pending->executing || _pageoffTryRetire(pending, manager->pCeUtils, NV_TRUE) == PAGEOFF_PENDING)) return NV_ERR_BUSY_RETRY;
    if (!manager->pCeUtils) {
        status = memmgrInitCeUtils(manager, NV_FALSE, NV_TRUE);
        if (status != NV_OK) return status;
    }
    CeUtils *ce = manager->pCeUtils;
    if (!ce || !ce->pChannel) return NV_ERR_INVALID_STATE;
    status = serverGetClientUnderLock(&g_resServ, hClient, &client);
    if (status != NV_OK) return status;
    status = memGetByHandle(client, hMemory, &memory);
    if (status != NV_OK) return status;
    if (!memory->pMemDesc || length > memdescGetSize(memory->pMemDesc)) return NV_ERR_INVALID_ARGUMENT;

    const NvBool remap = nv_requires_dma_remap(nv);
    NvU64 runs = 1;
    for (NvU64 i = 1; i < pageCount; i++) if (pages[i] != pages[i - 1] + RM_PAGE_SIZE) runs++;
    nvrm_pageoff_last_runs = runs;
    nvrm_pageoff_last_pages = pageCount;
    const NvBool coalesced = !remap && runs <= pageCount / 2;
    NvU32 rangeCount = coalesced ? (NvU32)runs : 1;
    const NvU32 capacity = remap ? NVRM_PAGEOFF_MAX_IOVA_RUNS : rangeCount;   // a mapped copy may be split further below
    NvrmPageoffTransfer *transfer = portMemAllocNonPaged(sizeof *transfer + capacity * sizeof(NvrmPageoffRange));
    if (!transfer) return NV_ERR_NO_MEMORY;
    portMemSet(transfer, 0, sizeof *transfer + capacity * sizeof(NvrmPageoffRange));
    transfer->nv = nv;
    transfer->ce = ce;
    transfer->client = ce->pChannel->hClient;
    transfer->channel = ce->pChannel->channelId;
    transfer->source = memory->pMemDesc;
    memdescAddRef(transfer->source);
    transfer->dmaPrivate = *dmaPrivate;
    *dmaPrivate = NULL;
    transfer->rangeCount = rangeCount;
    transfer->executing = NV_TRUE;
    if (!nv_dma_pageoff_attach(nv, transfer)) { _pageoffDestroy(transfer); return NV_ERR_BUSY_RETRY; }

    // Create every destination before the first submit so an allocation or
    // mapper failure cannot strand an already queued prefix of a batch.
    if (coalesced) {
        NvU64 i = 0, off = 0;
        for (NvU32 r = 0; r < rangeCount && off < length; r++) {
            NvU64 n = 1;
            while (i + n < pageCount && pages[i + n] == pages[i] + n * RM_PAGE_SIZE) n++;
            NvU64 bytes = n * RM_PAGE_SIZE;
            if (bytes > length - off) bytes = length - off;
            status = _pageoffMakeRange(gpu, &transfer->ranges[r], &pages[i], n, off, bytes,
                                       NV_TRUE, NV_FALSE, transfer->dmaPrivate);
            if (status != NV_OK) { _pageoffDestroy(transfer); return status; }
            off += bytes;
            i += n;
        }
    } else {
        status = _pageoffMakeRange(gpu, &transfer->ranges[0], pages, pageCount, 0, length,
                                   runs == 1, remap, transfer->dmaPrivate);
        if (remap && runs == 1 && status != NV_OK) {
            // Some mappers can supply only multiple IOVA segments; retry
            // with a noncontiguous RM address array before starting any CE work.
            memdescDestroy(transfer->ranges[0].descriptor);
            transfer->ranges[0].descriptor = NULL;
            status = _pageoffMakeRange(gpu, &transfer->ranges[0], pages, pageCount, 0, length,
                                       NV_FALSE, remap, transfer->dmaPrivate);
        }
        if (status != NV_OK) { _pageoffDestroy(transfer); return status; }
    }
    const NvBool mappedRuns = remap && _pageoffCoalesceMapped(gpu, transfer, pageCount, length);
    rangeCount = transfer->rangeCount;
    if (coalesced || mappedRuns) nvrm_pageoff_coalesced++; else nvrm_pageoff_perpage++;

    status = NV_OK;
    for (NvU32 r = 0; r < rangeCount; r++) {
        NvrmPageoffRange *range = &transfer->ranges[r];
        if (!range->descriptor) break;
        CEUTILS_MEMCOPY_PARAMS copy = {0};
        copy.pDstMemDesc = range->descriptor;
        copy.pSrcMemDesc = transfer->source;
        copy.srcOffset = range->sourceOffset;
        copy.length = range->length;
        copy.flags = NV0050_CTRL_MEMSET_FLAGS_ASYNC;
        if (transfer->channelGone) { status = NV_ERR_INVALID_STATE; break; }
        NvU64 before = ce->lastSubmittedPayload;
        status = ceutilsMemcopy(ce, &copy);
        if (transfer->channelGone) {
            // A reentrant native channel teardown may invalidate ce while an
            // RM submission is servicing interrupts. The transaction remains
            // ours until this call returns; never dereference the retired CE.
            transfer->attempted = NV_TRUE;
            status = NV_ERR_INVALID_STATE;
            break;
        }
        // RM advances its payload before queueing all fragments. A changed
        // counter on error therefore remains outstanding until there is proof.
        if (ce->lastSubmittedPayload != before || status == NV_OK) {
            transfer->attempted = NV_TRUE;
            transfer->target = ce->lastSubmittedPayload;
        }
        if (status != NV_OK) break;
        if (!copy.submittedWorkId || copy.submittedWorkId != transfer->target) { status = NV_ERR_INVALID_STATE; break; }
    }

    transfer->executing = NV_FALSE;
    if (!transfer->attempted) { _pageoffDestroy(transfer); return status; }
    for (NvU32 spins = 0; spins < 200000; spins++) {
        NvrmPageoffRetire retired = _pageoffTryRetire(transfer, ce, NV_FALSE);
        if (retired != PAGEOFF_PENDING) return retired == PAGEOFF_RETIRED_FENCE ? status : NV_ERR_GENERIC;
        if (status != NV_OK || transfer->channelGone) break;
        osDelayUs(10);
    }
    NvrmPageoffRetire retired = _pageoffTryRetire(transfer, ce, NV_TRUE);
    if (retired != PAGEOFF_PENDING) return retired == PAGEOFF_RETIRED_FENCE ? status : NV_ERR_GENERIC;
    // The slot owns all resources, including the source and prepared pin.
    // Adopt the caller's prepare before releasing the RM locks, if offered.
    if (lifetimeAck) *lifetimeAck = nv_dma_pageoff_adopt(transfer->dmaPrivate) ? NVRM_SS_DMA_LIFETIME_ACK : 0u;
    return NV_ERR_TIMEOUT;
}

NV_STATUS nvrm_ce_copy_to_pages(nv_state_t *nv, NvU32 hClient, NvU32 hMemory,
                               const NvU64 *pages, NvU64 pageCount, NvU64 length,
                               NvU64 *pUsec, void *dmaPrivate, NvU32 *lifetimeAck)
{
    THREAD_STATE_NODE threadState;
    NV_STATUS status;
    void *fp;
    nvidia_stack_t *sp = NULL;
    NvU64 t0, t1;
    if (lifetimeAck) *lifetimeAck = NVRM_SS_DMA_LIFETIME_SAFE;
    if (!nv || !pages || !dmaPrivate || !pageCount || pageCount > NV_U32_MAX ||
        pageCount > NV_U64_MAX / RM_PAGE_SIZE || !length || length > pageCount * RM_PAGE_SIZE) {
        nv_dma_pageoff_release(dmaPrivate);
        return NV_ERR_INVALID_ARGUMENT;
    }
    NV_ENTER_RM_RUNTIME(sp, fp);
    threadStateInit(&threadState, THREAD_STATE_FLAGS_NONE);
    t0 = osGetMonotonicTimeNs();
    status = rmapiLockAcquire(API_LOCK_FLAGS_NONE, RM_LOCK_MODULES_OSAPI);
    if (status == NV_OK) {
        OBJGPU *gpu = NV_GET_NV_PRIV_PGPU(nv);
        status = gpu ? rmDeviceGpuLocksAcquire(gpu, GPUS_LOCK_FLAGS_NONE, RM_LOCK_MODULES_OSAPI) : NV_ERR_INVALID_STATE;
        if (status == NV_OK) {
            status = _pageoffCopyLocked(nv, gpu, hClient, hMemory, pages, pageCount, length, &dmaPrivate, lifetimeAck);
            rmDeviceGpuLocksRelease(gpu, GPUS_LOCK_FLAGS_NONE, NULL);
        }
        rmapiLockRelease();
    }
    t1 = osGetMonotonicTimeNs();
    if (pUsec) *pUsec = (t1 - t0) / 1000;
    threadStateFree(&threadState, THREAD_STATE_FLAGS_NONE);
    NV_EXIT_RM_RUNTIME(sp, fp);
    // If admission, lookup or allocation failed before taking ownership,
    // the wrapper still owns the original extra prepare reservation.
    nv_dma_pageoff_release(dmaPrivate);
    return status;
}

// Called by the admitted NVRM worker outside any interrupt context. The
// same RM locks used by submission and native channel destruction protect
// the pending slot. A retired unconfirmed channel cannot be polled.
NvBool nvrm_pageoff_poll(nv_state_t *nv)
{
    THREAD_STATE_NODE threadState;
    NvBool pending = NV_TRUE;
    void *fp;
    nvidia_stack_t *sp = NULL;
    NV_ENTER_RM_RUNTIME(sp, fp);
    threadStateInit(&threadState, THREAD_STATE_FLAGS_NONE);
    if (rmapiLockAcquire(API_LOCK_FLAGS_NONE, RM_LOCK_MODULES_OSAPI) == NV_OK) {
        OBJGPU *gpu = NV_GET_NV_PRIV_PGPU(nv);
        if (!gpu) pending = NV_FALSE;
        else if (rmDeviceGpuLocksAcquire(gpu, GPUS_LOCK_FLAGS_NONE, RM_LOCK_MODULES_OSAPI) == NV_OK) {
            NvrmPageoffTransfer *transfer = _pageoffGet(gpu);
            MemoryManager *manager = GPU_GET_MEMORY_MANAGER(gpu);
            if (!transfer) pending = NV_FALSE;
            else if (!manager || transfer->executing) pending = NV_FALSE;
            else if (_pageoffTryRetire(transfer, manager->pCeUtils, NV_TRUE) != PAGEOFF_PENDING) pending = NV_FALSE;
            else pending = !transfer->channelGone && transfer->ce == manager->pCeUtils;
            rmDeviceGpuLocksRelease(gpu, GPUS_LOCK_FLAGS_NONE, NULL);
        }
        rmapiLockRelease();
    }
    threadStateFree(&threadState, THREAD_STATE_FLAGS_NONE);
    NV_EXIT_RM_RUNTIME(sp, fp);
    return pending;
}
