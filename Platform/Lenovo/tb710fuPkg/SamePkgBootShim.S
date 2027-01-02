// 112-byte BootShim for the same-package boot_a (stock Android kernel + UEFI FD).
// Unlike the standalone boot_a where the FD source is page-aligned, the
// MultiBootKernelPatcher Shim slot is only 4-byte aligned (e.g. 0x298a8a4),
// so the copy loop uses 4-byte ldr/str instead of 16-byte ldp/stp.
// Preserves x0 (ABL DTB) and x30 (LR = BaseImage + 4) untouched.
    .arch armv8-a
    .text
    .global _start
_start:
    adr     x1, 0x70            // +0x00: FD source = Shim slot + 112
    b       code_start          // +0x04
    .space  0x30                // +0x08..0x37
    .ascii  "ARM\x64"           // +0x38 (ARM64 Image magic)
    .long   0                   // +0x3c
code_start:                     // +0x40
    mov     x4, x1
    mov     x5, #0xa7100000
    mov     x7, x5
    mov     x6, #0x300000       // UEFI FD size (3 MiB)
1:
    ldr     w2, [x4], #4
    str     w2, [x7], #4
    subs    x6, x6, #4
    b.ne    1b
    dsb     sy
    br      x5
    .space  0x8                 // pad to exactly 112 bytes (0x70)
