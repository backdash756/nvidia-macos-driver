# Custom 3.3 · Wake notification ordering

A Tahoe 25G241 stack sample captured the single-head wake freeze. RM, its
channels, NVKMS and the framebuffer mode/surface commit completed. All 200
samples of the NVRMFB PM callout show DidWake(true) entering AppleHDAController's
framebuffer notification, reaching AppleHDAHDMI_DPDriver::message and waiting
for the audio driver's workloop. The owning PM callout was in power-rail restore,
waiting in AppleHDAController::handleCodecCommandAction via sleepGate for a
codec command. Both graphics workloops waited for the NVRMFB thread. The stack
establishes that dependency; the codec's missing response and any closed
dependency cycle remain unproven.

Use the existing GPU-back worker to finish the family wake once RM, the
display and the root domain's full wake are ready. The framebuffer PM callout
returns its implied acknowledgement promptly. The priority root-domain
interest matches IOGraphics' registration and enqueues work without entering
the framebuffer gate. A claimed wake is consumed under that gate. Paging and
the server connection signal precede DidWake(true), as in the native
IOGraphics handleEvent and the Tahoe binary. Preserve both DidWake forms,
the accumulated dark-wake balancing and DidPowerOn. The existing display
commit/retry paths remain in place. If the codec PM callout independently
stalls device wake, root readiness will remain pending and the trace will
show that distinction.

Relevant host tests passed: family-wake event permutations, cancellation,
dark wake, concurrent claim and actual gated notification order; display
power/wake retry; bounded gate; DPMS head-off; asleep flip classification.
The standalone NVRMFB build and link reported zero warnings. Hardware
acceptance remains pending.

References: [IOGraphics-599](https://github.com/apple-oss-distributions/IOGraphics/blob/IOGraphics-599/IOGraphicsFamily/IOFramebuffer.cpp),
[XNU root-domain PM](https://github.com/apple-oss-distributions/xnu/blob/main/iokit/Kernel/IOPMrootDomain.cpp),
[XNU service PM](https://github.com/apple-oss-distributions/xnu/blob/main/iokit/Kernel/IOServicePM.cpp).
