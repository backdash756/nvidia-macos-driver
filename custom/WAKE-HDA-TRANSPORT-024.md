# Custom 3.3 · Read-only HDA wake transport trace

The 024 hardware run confirms the function-local ReBAR restore marker and
the existing framebuffer PM acknowledgement and topology deferral. Native
AppleHDA still occupies the command slot in the same widget power-restore
paths as 023. Root completion and paging remain pending. A preceding
display-only sleep recovered normally; kernel CPU assertions attributed to
the re-enumerated Broadcom USB hub prevented system sleep in that attempt.

There is no evidence yet for a further functional patch. Collect targeted
controller snapshots on the NVIDIA HDA function (same PCI bus, slot and
provider, vendor NVIDIA, class HDA, function 1). The independent NVRMFB
diagnostic worker samples a baseline, immediately after GPU resume and
approximately ten and twelve seconds later. Each snapshot uses the
provider's assigned BAR0 mapping with read-only access. Require D0, memory
decode enabled, a valid BAR and matching mapped address/length; recheck
power, address and the diagnostic generation before reading. Stop or sleep
invalidates a pending trace. No additional codec verbs, DMA ring contents,
register writes or acknowledgements, and no wait on the graphics PM path.

Capture command/PMCSR/MSI control and the standard HDA controller, interrupt,
clock and CORB/RIRB pointer/control/status registers. A stable RIRB pointer
while CORB advances and the wall clock runs supports a missing response
hypothesis; advancing RIRB with pending command processing calls for
interrupt/service analysis. The snapshots are asynchronous, not an atomic
controller dump, and STATESTS zero alone does not establish codec absence.

Nine scoped host tests passed, including register offsets/widths, refusal
to read an unavailable decoder, the prior family wake and codec probe guards,
display power/retry, DPMS, flip, and audio configuration/topology tests.
NVRMFB build and link reported zero warnings. Hardware acceptance remains pending.

Register reference: [Linux HDA register definitions](https://github.com/torvalds/linux/blob/master/include/sound/hda_register.h).
