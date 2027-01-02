#!/usr/bin/env python3
r"""Pack TB710FU boot_a = first-stage UEFI only (4 KiB BaseImage placeholder); stock Android kernel moved to ESP \EFI\TB710FU\ANDROID.IMG.

Layout follows the production kShimC boot_a (backup-uefi-sec-20261226/boot_a.live.img):
  [Image-00 HyperOS stock Android kernel (BASE_IMAGE)] [Attached Shim = BootShim + UEFI FD]
  [Image-01 U-Boot / UEFI (FreeExec)] [KPMF manifest]
gzip-compressed into an Android boot v4 kernel segment, AVB-signed with the
live boot_a baseline (pubkey 2597c218, SHA256_RSA4096, salt b344ddc1,
rollback 1736035200, three props). Never touches a device.

Usage: pack_boot_a_esp_android.py <UEFI_FD> <OUTPUT_BOOT_A_IMG>

External inputs are configurable via environment variables:
  TB710FU_ROOT      workspace root containing tools/ and boot_a backup
  TB710FU_LIVE_BOOT_A  production boot_a backup used as AVB/layout template
  TB710FU_PACKER    MultiBootKernelPatcher binary
  TB710FU_AVBTOOL   avbtool.py script
  TB710FU_AVB_KEY   AVB RSA4096 private key matching the device boot_a pubkey
"""
import gzip
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

PKG = Path(__file__).resolve().parent
ROOT = Path(os.environ.get('TB710FU_ROOT', str(PKG.parents[2])))
LIVE = Path(os.environ.get('TB710FU_LIVE_BOOT_A', str(ROOT / 'work_disk/backup-uefi-sec-20261226/boot_a.live.img')))
BOOTSHIM = PKG / 'SamePkgBootShim.bin'
PACKER = Path(os.environ.get('TB710FU_PACKER', str(ROOT / 'tools/TB710FU-Archlinux/out/MultiBootKernelPatcher')))
AVBTOOL = Path(os.environ.get('TB710FU_AVBTOOL', str(ROOT / 'tools/armadaos-freedom/packages/kshim-tools/vendor/avbtool.py')))
KEY = Path(os.environ.get('TB710FU_AVB_KEY', str(ROOT / 'tools/testkey_rsa4096.pem')))
PAGE = 4096
PART_SIZE = 100663296

ANDROID_SIZE = 0x1000  # 4 KiB placeholder; stock Android kernel now lives on ESP
UBOOT_OFF = 0x2800000
UBOOT_SIZE = 0x18A798


def main():
    fd_path = Path(sys.argv[1])
    out = Path(sys.argv[2])

    boot = LIVE.read_bytes()
    assert boot[:8] == b'ANDROID!'
    kernel_size = struct.unpack_from('<I', boot, 8)[0]
    dec = zlib.decompressobj(16 + zlib.MAX_WBITS)
    raw = dec.decompress(boot[PAGE:PAGE + kernel_size])
    assert len(raw) == 0x298A8A4, f'unexpected production packed kernel size 0x{len(raw):x}'
    assert raw[0x38:0x3C] == b'ARM\x64'
    assert raw[raw.find(b'KPMF') + 8:raw.find(b'KPMF') + 12] == struct.pack('<I', 3)

    info = subprocess.check_output([sys.executable, '-B', str(AVBTOOL), 'info_image',
                                    '--image', str(LIVE)], text=True)
    salt = re.search(r'Salt:\s+([0-9a-f]+)', info).group(1)
    rollback = re.search(r'Rollback Index:\s+(\d+)', info).group(1)
    props = list(dict.fromkeys(re.findall(r"Prop: (\S+) -> '([^']*)'", info)))

    shim = BOOTSHIM.read_bytes() + fd_path.read_bytes()
    words = [struct.unpack_from('<I', shim, o)[0] for o in range(0, 16, 4)]
    assert any((w >> 26) in (0x05, 0x25) for w in words), 'BootShim must start with ARM64 branch instructions'

    work = Path(tempfile.mkdtemp(prefix='tb710fu-samepkg.'))
    try:
        (work / 'Image.android').write_bytes(raw[:ANDROID_SIZE])
        (work / 'Image.uboot').write_bytes(raw[UBOOT_OFF:UBOOT_OFF + UBOOT_SIZE])
        (work / 'shim.bin').write_bytes(shim)
        cfg = '\n'.join([
            '[Pack]', 'Shim=shim.bin', 'Output=PackedKernel',
            'Default=Image-00', 'Timeout=3000', '',
            '[Image-00]', 'Name=HyperOS', 'Path=Image.android',
            'Type=Linux', 'BaseImage=true', 'Align=21', '',
            '[Image-01]', 'Name=U-Boot / UEFI', 'Path=Image.uboot',
            'Type=FreeExec', 'BaseImage=false', 'Align=21', '',
            '[Manifest]', 'Type=Manifest', '',
        ])
        (work / 'build.cfg').write_text(cfg)
        subprocess.run([str(PACKER), 'build.cfg'], cwd=work, check=True)
        packed = (work / 'PackedKernel').read_bytes()
    finally:
        shutil.rmtree(work, ignore_errors=True)

    assert packed[0x38:0x3C] == b'ARM\x64'
    moff, msize, shoff = struct.unpack_from('<3Q', packed, 0x20)
    assert packed[moff:moff + 4] == b'KPMF' and msize == 0x10C
    assert packed[shoff:shoff + len(shim)] == shim

    payload = gzip.compress(packed, compresslevel=9, mtime=0)
    hdr = bytearray(boot[:PAGE])
    struct.pack_into('<I', hdr, 8, len(payload))
    body = bytes(hdr) + payload + b'\0' * (-len(payload) % PAGE)
    assert len(body) < PART_SIZE - 1024 * 1024

    tmp = out.with_suffix('.unsigned')
    tmp.write_bytes(body)
    cmd = [sys.executable, '-B', str(AVBTOOL), 'add_hash_footer',
           '--image', str(tmp), '--partition_size', str(PART_SIZE),
           '--partition_name', 'boot', '--salt', salt,
           '--algorithm', 'SHA256_RSA4096', '--key', str(KEY),
           '--rollback_index', rollback]
    for k, v in props:
        cmd += ['--prop', f'{k}:{v}']
    subprocess.run(cmd, check=True)
    os.replace(tmp, out)

    print(f'packed {out} ({out.stat().st_size} bytes), packed_kernel={len(packed)} gzip={len(payload)}')
    print('manifest @0x%x size=0x%x shim @0x%x size=0x%x' % (moff, msize, shoff, len(shim)))
    print('sha256 %s' % hashlib.sha256(out.read_bytes()).hexdigest())


if __name__ == '__main__':
    main()
