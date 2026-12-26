#pragma once

// Pure range validation shared by NVRM and its host test.
static inline bool nv_dma_page_count_valid(unsigned long long pages, unsigned long long pageSize)
{
    return pages && pageSize && pages <= (~0ULL / pageSize) && pages <= (~0ULL / sizeof(unsigned long long));
}

template <typename Address>
static bool nv_dma_accept_segment(Address *addresses, bool contiguous, unsigned long long offset,
                                  unsigned long long total, unsigned long long pageSize, unsigned int bits,
                                  unsigned long long iova, unsigned long long length)
{
    if (!addresses || !pageSize || !bits || bits > 64 || !length || offset >= total ||
        length > total - offset || offset % pageSize || length % pageSize || iova % pageSize) return false;
    const unsigned long long limit = bits == 64 ? ~0ULL : (1ULL << bits) - 1;
    if (iova > limit || length - 1 > limit - iova) return false;
    if (contiguous) {
        if (!offset) addresses[0] = iova;
        else if (offset > ~0ULL - addresses[0] || iova != addresses[0] + offset) return false;
    } else {
        for (unsigned long long pos = 0; pos < length; pos += pageSize)
            addresses[(offset + pos) / pageSize] = iova + pos;
    }
    return true;
}
