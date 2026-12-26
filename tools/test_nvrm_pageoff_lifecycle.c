/* SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0 */
#include <assert.h>
#include <limits.h>
#include "nvrm_pageoff_lifecycle.h"

int main(void)
{
    // No pushbuffer was submitted: admission/allocation failure can unwind.
    assert(nvrm_pageoff_can_retire(0, 0, 0, 0, 0, 0, 0));
    // Previous batch prefix completed, but an additional failed submit may
    // have advanced the counter without a final marker.
    assert(!nvrm_pageoff_can_retire(1, 1, 12, 11, 12, 0, 0));
    assert(nvrm_pageoff_can_retire(1, 1, 12, 12, 12, 0, 0));
    assert(nvrm_pageoff_can_retire(1, 1, 12, 13, 13, 0, 0));
    // Idle proof allows safe cleanup after a partial submission but cannot
    // represent a successful transfer: the fence predicate remains false.
    assert(nvrm_pageoff_can_retire(1, 1, 12, 11, 12, 1, 0));
    assert(!nvrm_pageoff_payload_done(12, 11, 12));
    // Failure, timeout, lost/reused CE channel and impossible payloads must
    // never cause a release. Terminal firmware confirmation may release.
    assert(!nvrm_pageoff_can_retire(1, 0, 12, 12, 12, 0, 0));
    assert(!nvrm_pageoff_can_retire(1, 0, 12, 12, 12, 1, 0));
    assert(!nvrm_pageoff_can_retire(1, 1, 12, 13, 12, 0, 0));
    assert(!nvrm_pageoff_can_retire(1, 1, 0, 0, 0, 0, 0));
    assert(nvrm_pageoff_can_retire(1, 0, 12, 0, 0, 0, 1));
    // CE software epochs handle 32-bit hardware semaphore wrap; don't use
    // raw 32-bit comparisons across generations.
    assert(nvrm_pageoff_payload_done(0x100000000ULL, 0x100000001ULL, 0x100000002ULL));
    assert(!nvrm_pageoff_payload_done(0x100000001ULL, 1, 0x100000002ULL));
    assert(nvrm_pageoff_payload_done(ULLONG_MAX, ULLONG_MAX, ULLONG_MAX));
    return 0;
}
