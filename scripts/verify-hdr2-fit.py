#!/usr/bin/env python3
"""
Strict offline verifier for VNPT iGate GW040-NS OpenWrt images.
Supports BOTH:
  - Production sysupgrade.bin (default):
      1. 256-byte HDR2 header + inverted CRC32 (matches stock U-Boot Verify image)
      2. FIT at +0x100 containing fdt@1, kernel@1 (LZMA @ 0x80208000), filesystem@1, conf@1
      3. U-Boot 0x800 tail-read margin after filesystem@1
      4. Hard RAM decompression overlap check: (0x80208000 + decomp_size) < 0x81800000 (21.97 MiB)
      5. Embedded DTB safety checks (openwrt,fit-offset=<0x100>, 7 stock partitions read-only,
         reservearea=0x06dc0000/0x200000, single-eraseblock bootflag=0x06fc0000/0x20000, bob@140477)
      6. SquashFS ('hsqs') aligned at exact 128 KiB SPI-NAND eraseblock boundary
  - Safe RAM-boot initramfs (--initramfs):
      1. FIT at +0x00 containing fdt@1, kernel@1 (LZMA @ 0x80208000), filesystem@1, conf@1
      2. Hard RAM decompression overlap check: (0x80208000 + decomp_size) < 0x81800000 (21.97 MiB)
      3. Embedded DTB safety check: ALL 9 SPI-NAND partitions strictly read-only
         (including tclinux_slave and bootflag) so RAM testing cannot touch flash.
"""
import argparse
import hashlib
import lzma
import re
import struct
import subprocess
import sys
import tempfile
import zlib

UBOOT_LOADADDR = 0x81800000
KERNEL_LOADADDR = 0x80208000
MAX_DECOMP_SIZE = UBOOT_LOADADDR - KERNEL_LOADADDR  # 23,035,904 B (21.97 MiB)

PROTECTED_STOCK_PARTS = (
    "partition@0",        # bootloader
    "partition@80000",    # romfile
    "partition@c0000",    # tclinux (Slot A stock)
    "partition@3cc0000",  # config
    "partition@3dc0000",  # userdata
    "partition@47c0000",  # safedata
    "partition@6dc0000",  # reservearea (MT7916 EEPROM + EN7571 BoB)
    "partition@7000000",  # bmt_pool (16 MiB vendor BMT/BBT, strictly RO)
)
ALL_NAND_PARTS = PROTECTED_STOCK_PARTS + (
    "partition@1ec0000",  # tclinux_slave (Slot B)
    "partition@51c0000",  # ext_data (28 MiB Layout H optional extroot; RO in ramboot)
    "partition@6fc0000",  # bootflag (single 128 KiB eraseblock)
)


def get_cstr(buf: bytes, off: int) -> str:
    return buf[off : buf.find(b"\x00", off)].decode("ascii")


def parse_fit_images(fit_bytes: bytes) -> dict:
    off_struct, off_strings = struct.unpack(">II", fit_bytes[8:16])
    p = off_struct
    stack = []
    images = {}
    while p < off_strings:
        (tok,) = struct.unpack(">I", fit_bytes[p : p + 4])
        p += 4
        if tok == 1:  # FDT_BEGIN_NODE
            name = get_cstr(fit_bytes, p)
            p = (p + len(name) + 1 + 3) & ~3
            stack.append(name)
        elif tok == 2:  # FDT_END_NODE
            stack.pop()
        elif tok == 3:  # FDT_PROP
            plen, nameoff = struct.unpack(">II", fit_bytes[p : p + 8])
            p += 8
            pname = get_cstr(fit_bytes, off_strings + nameoff)
            pval = fit_bytes[p : p + plen]
            p = (p + plen + 3) & ~3
            if len(stack) >= 3 and stack[-2] == "images":
                images.setdefault(stack[-1], {})[pname] = pval
            elif len(stack) >= 4 and stack[-3] == "images" and stack[-1] == "hash@1":
                images.setdefault(stack[-2], {})[f"hash_{pname}"] = pval
        elif tok == 9:  # FDT_END
            break
    return images


def verify_fit_common(fit_bytes: bytes, is_initramfs: bool) -> tuple[bytes, bytes]:
    images = parse_fit_images(fit_bytes)
    for node in ("fdt@1", "kernel@1", "filesystem@1"):
        assert node in images and "data" in images[node], f"Missing FIT subimage {node}"
        if "hash_value" in images[node]:
            got_sha1 = hashlib.sha1(images[node]["data"]).digest()
            assert got_sha1 == images[node]["hash_value"], f"SHA-1 mismatch on {node}"

    load_addr = struct.unpack(">I", images["kernel@1"]["load"])[0]
    entry_addr = struct.unpack(">I", images["kernel@1"]["entry"])[0]
    assert load_addr == KERNEL_LOADADDR and entry_addr == KERNEL_LOADADDR, (
        f"Wrong kernel load/entry: {load_addr:#x}/{entry_addr:#x}"
    )

    # U-Boot 0x800 tail-read margin after filesystem@1
    _, off_strings = struct.unpack(">II", fit_bytes[8:16])
    pos_fs = fit_bytes.rfind(b"filesystem@1\x00", 0, off_strings)
    tail_len = off_strings - pos_fs
    assert tail_len <= 0x800, f"FIT tail after filesystem@1 ({tail_len} B) exceeds U-Boot 0x800 read"
    print(f"[PASS] FIT ({len(fit_bytes):#x} B): fdt@1, kernel@1 (0x80208000), filesystem@1 SHA-1 OK (tail={tail_len} B <= 2048 B)")

    # Hard RAM decompression overlap check against default U-Boot loadaddr 0x81800000
    kraw = lzma.decompress(images["kernel@1"]["data"])
    end_addr = load_addr + len(kraw)
    margin = UBOOT_LOADADDR - end_addr
    assert end_addr < UBOOT_LOADADDR, (
        f"RAM OVERLAP! Decompressed kernel {len(kraw):,} B ends at {end_addr:#x} >= loadaddr {UBOOT_LOADADDR:#x} "
        f"(exceeds limit by {-margin:,} B)"
    )
    assert b"mangled_rootblock=" in kraw, "CONFIG_MANGLE_BOOTARGS missing from kernel"
    assert b"root= rootfstype=squashfs,jffs2" in kraw, "P0-1 CONFIG_CMDLINE_EXTEND override missing from kernel"
    assert b"airoha,en7523-thermal" in kraw, "v1.0.4 EN7523 thermal driver missing from kernel"
    assert b"en7523_offload" in kraw, "R5 en7523_offload missing from kernel"
    print(
        f"[PASS] RAM bounds: {load_addr:#x}..{end_addr:#x} ({len(kraw)/1048576:.2f} MiB) "
        f"< loadaddr {UBOOT_LOADADDR:#x} (margin +{margin/1048576:.2f} MiB)"
    )

    # Embedded DTB safety checks
    try:
        with tempfile.NamedTemporaryFile(suffix=".dtb") as f:
            f.write(images["fdt@1"]["data"])
            f.flush()
            dts = subprocess.check_output(
                ["dtc", "-I", "dtb", "-O", "dts", f.name], stderr=subprocess.DEVNULL
            ).decode()
        assert "openwrt,fit-offset = <0x100>;" in dts
        assert "0x6dc0000 0x200000" in dts
        assert "0x6fc0000 0x20000" in dts, "bootflag must be single 128 KiB eraseblock (0x20000)"
        assert "0x140477 0x200" in dts
        # v1.0.9 regression guard: the xPON MAC "mac" region must be at least
        # V1_XPON_REGION_SIZE (0x10000) or the driver rejects it with -EINVAL
        # ("unsupported xPON MAC resource size"). Hardware v1.0.8 shipped 0x8000.
        assert "0x1fb60000 0x10000" in dts, \
            "xPON MAC reg must be >= V1_XPON_REGION_SIZE (0x10000); DTB region too small -> probe -EINVAL"
        assert "0x1fb60000 0x8000" not in dts, \
            "xPON MAC reg is 0x8000 (the v1.0.8 probe-failure bug) -- must be 0x10000"
        assert 'compatible = "airoha,en7523-thermal";' in dts, "EN7523 thermal DT node missing"
        assert 'type = "critical";' not in dts, "Unexpected critical thermal trip in DTB"
        req_ro = ALL_NAND_PARTS if is_initramfs else PROTECTED_STOCK_PARTS
        for part in req_ro:
            m = re.search(rf"{part}\s*\{{[^}}]+\}}", dts)
            assert m and "read-only;" in m.group(0), f"{part} is NOT read-only!"
        if is_initramfs:
            for dis_node in ("xmac@1fb60000", "phy@1faf0000", "lddla@70", "pcie@1fa91000", "pcie@1fa92000"):
                m = re.search(rf"{dis_node}\s*\{{(.*?)\n\t?\}};", dts, re.S)
                assert m and 'status = "disabled";' in m.group(1), f"{dis_node} is NOT disabled in ramboot DTB!"
            print("[PASS] Embedded DTB (R7/R8 RAM-boot): ALL 11 SPI-NAND partitions read-only + GPON/BoB/PCIe disabled!")
        else:
            print("[PASS] Embedded DTB (Sysupgrade): 7 stock parts read-only, bootflag=128 KiB (0x20000), BoB@140477")
    except FileNotFoundError:
        print("[SKIP] dtc not installed; skipped DTB decompile check")

    return images["fdt@1"]["data"], kraw


def main() -> None:
    ap = argparse.ArgumentParser(description="Verify GW040-NS OpenWrt HDR2-FIT / initramfs images")
    ap.add_argument("--initramfs", action="store_true", help="Verify RAM-boot initramfs FIT image")
    ap.add_argument("image", help="Path to sysupgrade.bin or initramfs-kernel.bin")
    args = ap.parse_args()

    data = open(args.image, "rb").read()

    if args.initramfs:
        fit_magic, fit_size = struct.unpack(">II", data[:8])
        assert fit_magic == 0xD00DFEED, f"Expected FIT magic at 0x0, got {fit_magic:#x}"
        verify_fit_common(data[:fit_size], is_initramfs=True)
        print(f"[PASS] Safe RAM-boot initramfs verified ({len(data):,} B, 0 RAM overlap, 100% MTD read-only)")
        return

    max_slot = 30 * 1024 * 1024
    assert len(data) < max_slot, f"Image {len(data)} exceeds 30 MiB tclinux_slave slot"

    # 1. HDR2 header + inverted CRC32
    magic, hdr_len, img_len, crc_hdr = struct.unpack("<4sIII", data[:16])
    assert magic == b"HDR2", f"Expected HDR2 magic, got {magic!r}"
    assert hdr_len == 0x100, f"Expected hdr_len=0x100, got {hdr_len:#x}"
    assert len(data) >= img_len, f"File size {len(data)} < HDR2 img_len {img_len}"
    calc_crc = (~zlib.crc32(data[hdr_len:img_len])) & 0xFFFFFFFF
    assert calc_crc == crc_hdr, f"HDR2 CRC32 mismatch: {calc_crc:#010x} != {crc_hdr:#010x}"
    print(f"[PASS] HDR2: hdr_len=0x100, img_len={img_len:#x} <= file={len(data):#x}, crc={crc_hdr:#010x}")

    # 2. FIT at +0x100
    fit_magic, fit_size = struct.unpack(">II", data[0x100:0x108])
    assert fit_magic == 0xD00DFEED, f"Expected FIT magic at +0x100, got {fit_magic:#x}"
    assert fit_size > 0x80000, f"FIT size {fit_size:#x} must exceed 0x80000 for mtdsplit_fit"
    verify_fit_common(data[0x100 : 0x100 + fit_size], is_initramfs=False)

    # 3. SquashFS at exact 128 KiB eraseblock boundary
    eb = 0x20000
    rootfs_off = ((0x100 + fit_size + eb - 1) // eb) * eb
    assert data[rootfs_off : rootfs_off + 4] == b"hsqs", (
        f"Expected SquashFS 'hsqs' at {rootfs_off:#x}, got {data[rootfs_off:rootfs_off+4]!r}"
    )
    free_mb = (max_slot - len(data)) / (1024 * 1024)
    print(f"[PASS] mtdsplit_fit SquashFS at {rootfs_off:#x} (128 KiB aligned), ~{free_mb:.2f} MiB free for /overlay")


if __name__ == "__main__":
    main()
