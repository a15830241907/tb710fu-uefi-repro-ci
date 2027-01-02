#include <AsmMacroLib.h>

/** Exit UEFI and branch directly into the stock Android kernel image.
  x0 = kernel entry (BaseImage + entry.offset + 4)
  x1 = ABL device tree pointer
  Follows the kShimC arm64_boot_linux contract: x0=DTB, x1..x3=0,
  mask all interrupts, stop the physical timer, dsb/isb, br entry.
**/
ASM_FUNC (Tb710fuBootLinux)
  mov   x8, x0
  mov   x0, x1
  mov   x1, xzr
  mov   x2, xzr
  mov   x3, xzr
  msr   daifset, #0xf
  mrs   x9, cntp_ctl_el0
  bic   x9, x9, #1
  msr   cntp_ctl_el0, x9
  dsb   sy
  isb
  br    x8
