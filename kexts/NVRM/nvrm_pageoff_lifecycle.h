#pragma once

/* Host-testable rules for retirement of a CE page-off transaction. */
static inline int nvrm_pageoff_payload_done(unsigned long long target,
                                            unsigned long long completed,
                                            unsigned long long submitted)
{
    return target && target <= completed && completed <= submitted;
}

static inline int nvrm_pageoff_can_retire(int attempted, int liveChannel,
                                         unsigned long long target,
                                         unsigned long long completed,
                                         unsigned long long submitted,
                                         int confirmedIdle, int confirmedChannelFree)
{
    return !attempted || confirmedChannelFree ||
           (liveChannel && (confirmedIdle || nvrm_pageoff_payload_done(target, completed, submitted)));
}
