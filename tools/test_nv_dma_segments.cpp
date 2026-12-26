#include "nv_dma_segments.h"
#include <cassert>
#include <cstdint>

int main()
{
    uint64_t a[4] = {};
    assert(nv_dma_page_count_valid(4, 4096));
    assert(!nv_dma_page_count_valid(0, 4096));
    assert(!nv_dma_page_count_valid(UINT64_MAX, 4096));
    assert(nv_dma_accept_segment(a, false, 0, 16384, 4096, 48, 0x8000, 8192));
    assert(nv_dma_accept_segment(a, false, 8192, 16384, 4096, 48, 0x10000, 8192));
    assert(a[0] == 0x8000 && a[1] == 0x9000 && a[2] == 0x10000 && a[3] == 0x11000);
    assert(nv_dma_accept_segment(a, true, 0, 16384, 4096, 48, 0x8000, 8192));
    assert(nv_dma_accept_segment(a, true, 8192, 16384, 4096, 48, 0xa000, 8192));
    assert(!nv_dma_accept_segment(a, true, 8192, 16384, 4096, 48, 0xb000, 8192));
    assert(!nv_dma_accept_segment(a, false, 0, 16384, 4096, 48, 0x8001, 4096));
    assert(!nv_dma_accept_segment(a, false, 0, 16384, 4096, 48, 0x8000, 4095));
    assert(!nv_dma_accept_segment(a, false, 8192, 16384, 4096, 48, 0x8000, 12288));
    assert(!nv_dma_accept_segment(a, false, 0, 16384, 4096, 32, 0xfffff000, 8192));
    assert(!nv_dma_accept_segment(a, false, 0, 16384, 4096, 64, UINT64_MAX - 4095, 8192));
    assert(!nv_dma_accept_segment(a, false, 0, 16384, 4096, 64, 0, 0));
    assert(!nv_dma_accept_segment(a, false, 16384, 16384, 4096, 64, 0x8000, 4096));
}
