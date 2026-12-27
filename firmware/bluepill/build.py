"""Build E2 single-switch USB CDC acquisition firmware using STM32CubeF1 v1.8.7.
The vendor package is read-only. No programmer or serial port is opened.
"""

import argparse, hashlib, os, re, shutil, subprocess, tempfile, struct, contextlib
from pathlib import Path
from verify_image import DESCRIPTOR, parse_hex, verify

cli = argparse.ArgumentParser(description=__doc__)
cli.add_argument(
    "--usb-no-serial",
    action="store_true",
    help="Build a separate CDC image for boards with a blank UID (no USB serial string).",
)
args = cli.parse_args()

D = Path(__file__).resolve().parent
SDK = Path(
    os.environ.get("STM32CUBE_F1", Path.home() / "STM32Cube/Repository/STM32Cube_FW_F1_V1.8.7")
).resolve()
demo = SDK / "Projects/STM3210E_EVAL/Applications/USB_Device/CDC_Standalone"
usb = SDK / "Middlewares/ST/STM32_USB_Device_Library"
hal = SDK / "Drivers/STM32F1xx_HAL_Driver"
cmsis = SDK / "Drivers/CMSIS"
dev = cmsis / "Device/ST/STM32F1xx"
templates = dev / "Source/Templates"
L = "arm-none-eabi-"
if not (demo / "Src/usbd_conf.c").is_file():
    raise SystemExit("Set STM32CUBE_F1 to STM32Cube_FW_F1_V1.8.7")


def source(path):
    return path.read_text("utf-8-sig", errors="replace")


def gen(name, code):
    Path(name).write_text(code, encoding="utf8", newline="\n")


@contextlib.contextmanager
def working_in(tmp):
    previous = Path.cwd()
    os.chdir(tmp)
    try:
        yield
    finally:
        os.chdir(previous)


with tempfile.TemporaryDirectory(prefix="op3cdc_") as tmp, working_in(tmp):
    for name in ("main.c", "sequence.h", "controller.h"):
        shutil.copyfile(D / name, name)
    conf = source(demo / "Inc/stm32f1xx_hal_conf.h")
    conf = conf.replace(
        "/* #define HAL_ADC_MODULE_ENABLED */", "#define HAL_ADC_MODULE_ENABLED"
    ).replace("#define HAL_CORTEX_MODULE_ENABLED */", "#define HAL_CORTEX_MODULE_ENABLED")
    gen("stm32f1xx_hal_conf.h", conf)
    conf = source(demo / "Inc/usbd_conf.h")
    conf = re.sub(r"(#define USBD_SELF_POWERED\s+)1", r"\g<1>1", conf)
    conf = re.sub(r"(#define +USBD_memset) .*", r"\1 memset", conf)
    conf = re.sub(r"(#define +USBD_memcpy) .*", r"\1 memcpy", conf)
    gen("usbd_conf.h", conf)
    gen(
        "main.h",
        '#pragma once\n#include "stm32f1xx_hal.h"\n#include "usbd_core.h"\n#include "usbd_cdc.h"\n#include "usbd_desc.h"\nvoid Error_Handler(void);\n',
    )
    shutil.copyfile(demo / "Inc/usbd_desc.h", "usbd_desc.h")
    desc = (
        source(demo / "Src/usbd_desc.c")
        .replace("STM32 Virtual ComPort in FS Mode", "Opto3D E2 Scan")
        .replace('"STMicroelectronics"', '"Opto3D"')
    )
    if args.usb_no_serial:
        # The ST template advertises string #3 but leaves all UTF-16 payload
        # words zero when UID0 + UID2 == 0. Declare an absent optional string
        # instead of giving unrelated boards an identical serial number.
        token = "USBD_IDX_SERIAL_STR,"
        if desc.count(token) != 1:
            raise RuntimeError("Unexpected ST device descriptor template")
        desc = desc.replace(token, "0x00,")
    gen("usbd_desc.c", desc)
    glue = source(demo / "Src/usbd_conf.c")
    # Blue Pill has a fixed D+ pull-up and no EVAL disconnect transistor.
    glue = (
        glue[: glue.index("  GPIO_InitTypeDef GPIO_InitStruct")]
        + glue[glue.index("  /* Enable USB Clock */") :]
    )
    glue = (
        glue[: glue.index("void HAL_PCDEx_SetConnectionState(")]
        + "void HAL_PCDEx_SetConnectionState(PCD_HandleTypeDef *p,uint8_t state){ (void)p;(void)state; }\n"
    )
    glue = glue.replace(
        "HAL_PCD_Init((PCD_HandleTypeDef *) pdev->pData);",
        "if(HAL_PCD_Init((PCD_HandleTypeDef *) pdev->pData)!=HAL_OK) Error_Handler();",
    )
    glue = glue.replace("  return mem;", "  return size <= sizeof(mem) ? mem : NULL;")
    gen("usbd_conf.c", glue)
    ld = (
        source(templates / "gcc/linker/STM32F103XB_FLASH.ld")
        .replace("0x20004FFF", "0x20005000")
        .replace("LENGTH = 128K", "LENGTH = 64K")
    )
    ld = ld[: ld.index("/DISCARD/")] + ld[ld.index(".ARM.attributes") :]
    ld = re.sub(
        r"(?m)^(\s*\.(?:preinit_array|init_array|fini_array|ARM\.extab|ARM))\s*:",
        r"\1 (READONLY) :",
        ld,
    )
    gen("app.ld", ld)
    # The ST vector/startup object provides Reset_Handler. No host C startup/stdio.
    gen("bare.c", "void _init(void) {}\n")
    files = [
        "bare.c",
        "main.c",
        "usbd_desc.c",
        "usbd_conf.c",
        templates / "system_stm32f1xx.c",
        templates / "gcc/startup_stm32f103xb.s",
        usb / "Class/CDC/Src/usbd_cdc.c",
        usb / "Core/Src/usbd_core.c",
        usb / "Core/Src/usbd_ctlreq.c",
        usb / "Core/Src/usbd_ioreq.c",
    ]
    files += [
        hal / "Src" / ("stm32f1xx_" + n + ".c")
        for n in (
            "hal",
            "hal_cortex",
            "hal_flash",
            "hal_flash_ex",
            "hal_rcc",
            "hal_rcc_ex",
            "hal_gpio",
            "hal_adc",
            "hal_adc_ex",
            "hal_pcd",
            "hal_pcd_ex",
            "ll_usb",
        )
    ]
    flags = [
        "-mcpu=cortex-m3",
        "-mthumb",
        "-Os",
        "-DSTM32F103xB",
        "-DUSE_HAL_DRIVER",
        "-DHSE_VALUE=8000000U",
        "-ffunction-sections",
        "-fdata-sections",
        "-I.",
        "-Werror=implicit-function-declaration",
    ]
    flags += [
        "-I" + str(d)
        for d in (
            cmsis / "Include",
            dev / "Include",
            hal / "Inc",
            usb / "Core/Inc",
            usb / "Class/CDC/Inc",
        )
    ]
    subprocess.run(
        [
            L + "gcc",
            *flags,
            *map(str, files),
            "-Tapp.ld",
            "-Wl,--gc-sections",
            "-nostartfiles",
            "--specs=nano.specs",
            "--specs=nosys.specs",
            "-o",
            "check.elf",
        ],
        check=True,
    )
    subprocess.run([L + "objcopy", "-O", "ihex", "check.elf", "check.hex"], check=True)
    subprocess.run([L + "objcopy", "-O", "binary", "check.elf", "check.bin"], check=True)
    code = Path("check.bin").read_bytes()
    symbols = {
        line.split()[2]: int(line.split()[0], 16)
        for line in subprocess.check_output([L + "nm", "check.elf"], text=True).splitlines()
        if len(line.split()) == 3
    }
    v = struct.unpack_from("<37I", code)
    assert v[0] == 0x20005000 and len(code) < 65536
    for loc, fn in (
        (1, "Reset_Handler"),
        (3, "HardFault_Handler"),
        (15, "SysTick_Handler"),
        (36, "USB_LP_CAN1_RX0_IRQHandler"),
    ):
        assert v[loc] == (symbols[fn] | 1), fn
    assert all(
        s in code
        for s in (b"OP3D-D", b"OP3D-E2", b"BOARD?", b"JOG ", b"START 4", b"POSE", b"STAT?")
    )
    print(subprocess.check_output([L + "size", "check.elf"], text=True))
    print("Vector and 64 KiB Flash checks passed.", len(code), "image bytes")
    info = verify("check.hex")
    if (
        info["image_bytes"] != len(code)
        or info["binary_sha256"] != hashlib.sha256(code).hexdigest()
    ):
        raise RuntimeError("ELF binary and HEX payload differ")
    dest = D / "Opto3D_E2.hex"
    if args.usb_no_serial:
        original, _ = parse_hex(dest.read_bytes())
        pos = original.index(DESCRIPTOR) + 16
        if original[pos] != 3 or code != original[:pos] + b"\x00" + original[pos+1:]:
            raise RuntimeError("Compatibility build must change only iSerialNumber from 3 to 0")
        dest = D / "Opto3D_E2_USB_NoSerial.hex"
        print(f"Only iSerialNumber changed at 0x{0x08000000 + pos:08X} (3 to 0)")
    with tempfile.NamedTemporaryFile(dir=D, delete=False) as staged:
        staging = Path(staged.name)
        staged.write(Path("check.hex").read_bytes())
    try:
        staging.replace(dest)
    finally:
        staging.unlink(missing_ok=True)
    print(dest.name, "SHA256", info["hex_sha256"])
