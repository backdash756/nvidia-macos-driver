# Custom 3.3 · Codec topology probing during wake

The 021 hardware test verified both power event registration and framebuffer
PM acknowledgement. RM resumed and the head relit. The root completion event
never arrived; consequently paging, server signalling and DidWake remained
pending. The two IOGraphics workloops were idle. WindowServer was waiting in
the framebuffer's external acknowledgement path for paging.

The full stack sample captures the same audio controller with two concurrent
callers. In all 200 samples the AppleHDAHDMI_DPDriver power callout is busy in
AppleHDAController::handleCodecCommandAction +198, and NVRMFB::audioFire via
NMHDATopologyService/IOHDACodecDevice::executeVerb is at +506. The local
AppleHDAController 600.2 binary shows that +198 is waiting for the outstanding
command slot (busy state); +506 is after submitting a command through the CORB
write pointer, waiting for completion. The previous stack had the same
two callers in those positions in 199 samples and swapped at one sample.
The topology worker's thread also carried the GPU-resume trace immediately
before the new capture. Its probe was started after GPU resume.

The active topology probe is an additional contender for the controller's
single command slot during required codec power restoration. A missing
physical response, controller interrupt or GPU/audio dependency may still
exist. HDAU enters PCI D0 before RM and ReBAR restoration. This alone does
not prove a hardware fault.

Keep 021's verified PM acknowledgement and notification ordering. Mark codec
topology work blocked from root WillSleep/GPU standby through the full family
wake. Check before the optional query, again after matching the service and
before accepting its snapshot. Retain the established same-display audio
association at successful physical relight while the transition is pending.
Refresh mapping after the existing root/GPU/display readiness and completed
family notifications. Cancelled sleep before GPU standby also re-enables
queries; normal DPMS, hotplug and audio matching remain supported. An already
dispatched topology read is allowed to return; this change prevents new
probes starting during the known wake overlap rather than cancelling HDA
commands. No new waits, timer or HDA transport changes are introduced.

The nine scoped host tests passed, including the actual codec-probe entry,
blocked/ready/cancelled state transitions, existing display retry and DPMS,
native paging/notifications, and codec mapping/topology tests. Standalone
NVRMFB build and link reported zero warnings. Hardware acceptance is pending.
