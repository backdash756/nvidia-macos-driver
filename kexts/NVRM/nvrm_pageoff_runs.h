/*
 * Copyright (c) 2026 NullMoth Systems.
 * SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
 */
#ifndef NVRM_PAGEOFF_RUNS_H
#define NVRM_PAGEOFF_RUNS_H

// Most runs of device addresses a mapped page-off is split into. A mapper normally returns one range for the whole
// descriptor; a mapping more fragmented than this is copied page by page as before.
#define NVRM_PAGEOFF_MAX_IOVA_RUNS 16u

// Pages in the run of consecutive addresses that starts at index first. 0 only for an index out of range.
static inline unsigned long long nvrm_pageoff_run_length(const unsigned long long *address, unsigned long long count,
                                                        unsigned long long first, unsigned long long pageSize)
{
    if (first >= count) return 0;
    unsigned long long n = 1;
    while (first + n < count && address[first + n - 1] <= ~0ULL - pageSize &&
           address[first + n] == address[first + n - 1] + pageSize) n++;
    return n;
}

// Number of runs, or 0 when there are more than limit.
static inline unsigned int nvrm_pageoff_count_runs(const unsigned long long *address, unsigned long long count,
                                                   unsigned long long pageSize, unsigned int limit)
{
    unsigned int runs = 0;
    for (unsigned long long i = 0; i < count; i += nvrm_pageoff_run_length(address, count, i, pageSize))
        if (++runs > limit) return 0;
    return runs;
}
#endif
