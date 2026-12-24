# Custom 3.3 · Function-local ReBAR wake restore

The 023 stack confirms that the 021 framebuffer PM acknowledgement and 022
topology-probe deferral both work. AppleHDA alone occupies the codec command
slot during widget power restoration. Across the three runs, HDAU enters D0
and its PM clamp is removed before NVRM restores the GPU's ReBAR size. Only
the ReBAR control differs; the shared bridge and BAR addresses are unchanged.
The previous guard unnecessarily disabled sibling memory decoding in this case.

Preserve the console guard and existing sibling quiescence for bridge/window
or BAR address changes and when the saved bridge is unavailable. For a known
unchanged bridge and BAR addresses, perform the ReBAR restore on function zero
only. The subsequent hardware test checks whether the audio power transition
then completes; the precise cause of the missing codec response remains open.

The unmodified reference build reproduced the archived production executable
byte-for-byte. The new NVRM build and link are warning-free; the BAR move and
console guard hosttests passed. The previous framebuffer corrections are
retained.
