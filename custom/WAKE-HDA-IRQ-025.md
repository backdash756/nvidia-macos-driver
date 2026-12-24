# Custom 3.3 · HDA response interrupt

The 025 hardware measurements show PCI D0, memory decode and bus mastering
enabled, active CORB/RIRB DMA and an advancing controller clock. CORB WP/RP
and RIRB WP move from 2 to 12 in ten seconds and to 14 after twelve seconds.
RIRBSTS remains 1 and INTSTS c0000000 in the three wake samples with interrupts
enabled. Native widget power restoration still waits at the codec-command
deadline and both IOGraphics workloops remain free. The physical response
ring advances; individual response values remain unobserved. Interrupt
delivery or handling is implicated.

The MSI capability has 64-bit addressing and per-vector masking capability.
Extend the existing read-only snapshots with MSI address, data, mask and
pending bits, respecting the capability layout. No change to native MSI
programming or the established wake fixes. The next hardware run also records
the native HDA kernel-debug subclass (0524) and the existing stack sample so
filter/response/timeout events can be correlated with the register snapshots.
A functional interrupt correction needs evidence of the failed routing or
service stage.

The targeted HDA register-layout, family-wake and codec-probe guard host tests
passed. NVRMFB build and link reported zero warnings.

Reference: [PCI MSI capability layout](https://github.com/torvalds/linux/blob/master/include/uapi/linux/pci_regs.h).
