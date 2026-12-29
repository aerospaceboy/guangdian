"""Opto3D controller Rev A. PCB coordinates in mm from top left, positive down."""

from pathlib import Path
import sys, math, json
from records import *

ROOT = Path(__file__).resolve().parents[1]
NAME = "Opto3D_F107_A"
LIB = ROOT / "src" / "parts"
lib, docs = library(LIB)
C = {}


def put(r, id, x, y, deg, nets, label=None, section=1):
    q, s, f = lib["C" + str(id)]
    pins = {str(a["num"]) for _, a in get(f, "PAD")}
    if isinstance(nets, str):
        nets = {str(i): n for i, n in enumerate(nets.split(), 1)}
    nets = {str(i): n for i, n in nets.items() if n and n != "-"}
    assert not (set(nets) - pins), (r, pins, nets)
    assert r not in C
    C[r] = dict(
        id="C" + str(id),
        x=x,
        y=y,
        angle=deg,
        pins=nets,
        all=sorted(pins),
        label=label or meta(q)["attributes"].get("Manufacturer Part") or meta(q)["title"],
        page=section,
    )


def rc(r, part, x, y, ns, deg=0, section=1):
    table = {
        "10k": 25804,
        "1k": 21190,
        "100k": 25803,
        "4k7": 23162,
        "5k1": 23186,
        "330R": 23138,
        "47R": 23182,
        "22R": 23345,
        "3k3": 22978,
        "0R": 21189,
        "100n": 14663,
        "1u": 15849,
        "10u": 15850,
        "33p": 1663,
        "100u/25V": 44589,
    }
    put(r, table[part], x, y, deg, ns, part, section)


def chip(ref, id, x, y, deg, nets, txt=None):
    put(ref, id, x, y, deg, nets, txt, P)


def p(ref, val, x, y, nets, ang=0):
    rc(ref, val, x, y, nets, ang, P)


# 12 V in, P-channel reverse protection (drain faces input), dedicated motor switch
P = 1
chip("J1", 158006, 17.0, 6, 180, "VIN GND", "VH 3.96 / 12V")
chip("F1", 19078755, 26.8, 6, 0, "VIN FUSED", "3A / 33V PTC")
chip("Q1", 5261064, 38.6, 6.5, 0, "REV_G FUSED V12", "P-MOS 40V")
chip("D1", 124196, 44.8, 8.0, 270, "V12 REV_G", "12V Zener")
p("R1", "10k", 40.7, 12.0, "REV_G GND")
chip("D2", 357961, 32, 15, 180, "V12 GND", "SMBJ15A")
p("C1", "100u/25V", 23.1, 15.2, "V12 GND")
chip("Q2", 5261064, 51.8, 6.5, 180, "MOT_G M_SW V12", "P-MOS 40V")
p("R2", "10k", 49.6, 11.9, "MOT_G V12")
chip("D3", 124196, 54, 13.1, 180, "V12 MOT_G", "12V Zener")
chip("F2", 142805, 61.3, 5.2, 0, "M_SW VM", "1.5A / 24V PTC")
chip("D4", 357961, 63.6, 13.5, 0, "VM GND", "SMBJ15A")
p("C2", "100u/25V", 73.5, 13.3, "VM GND")
chip("Q3", 20526, 46, 18.25, 0, "MOTOR_BASE GND M_PULL", "MMBT3904")
p("R3", "10k", 42.7, 18.7, "K_ON MOTOR_BASE")
p("R46", "1k", 45, 14.5, "MOT_G M_PULL", 270)
p("R4", "100k", 49.6, 18.5, "MOTOR_BASE GND", 90)
chip("U1", 111280, 29.8, 23, 0, "V12 GND V5", "K7805-1000R3")
p("C3", "10u", 22.5, 22.6, "V12 GND", 90)
p("C4", "10u", 37.1, 21.7, "V5 GND", 90)
p("C5", "100n", 37, 26.5, "V5 GND", 90)
chip("U2", 51118, 41.7, 24.6, 0, "V5 GND V5 - V33", "AP2112K-3.3")
p("C6", "1u", 41.7, 28, "V5 GND")
p("C7", "1u", 41.6, 21.2, "V33 GND")
p("C8", "10u", 45.4, 24, "V33 GND", 90)
p("R5", "1k", 39.4, 31, "V33 LED_PWR")
chip("D5", 72043, 35.8, 31, 180, "GND LED_PWR", "PWR / GREEN")
# Hardwired door + stop + manual reset. K1 NC terminals stay open.
P = 2
chip("J3", 131342, 4.4, 31, 90, "STOP_IN STOP_DOOR STOP_DOOR LOOP_OK LOOP_OK K_ON", "PH6 / SAFETY")
chip("F3", 146252, 14.1, 17, 0, "V12 STOP_IN", "0.50A PTC")
chip(
    "K1",
    28089,
    15.7,
    34,
    0,
    {1: "K_ON", 16: "GND", 4: "LOOP_OK", 8: "K_ON", 13: "L_FUSE", 9: "L_SAFE"},
    "G5V-2 DC12",
)
chip("D6", 81598, 16, 21.3, 180, "K_ON GND", "1N4148W")
chip("F4", 146252, 24.8, 34, 270, "V5 L_FUSE", "0.50A PTC")
p("R6", "4k7", 25.7, 40.2, "K_ON ARM_BASE")
chip("Q4", 20526, 29.8, 41.2, 180, "ARM_BASE GND RUN_N", "MMBT3904")
p("R7", "100k", 26, 43, "ARM_BASE GND")
p("R8", "10k", 33.8, 42.5, "RUN_N V33")
p("R9", "3k3", 9, 18.6, "K_ON LED_ARM", 90)
chip("D7", 72038, 9, 22.1, 270, "GND LED_ARM", "ARM / AMBER")
# 74HCT139 Y1, Y2 are active LOW. 00, 11, and disabled -> OFF.
chip(
    "U3", 2872800, 24.1, 52.8, 0, "RUN_N LA LB - GATE_A GATE_B - GND - - - - GND GND V5 V5", "74HCT139D"
)
p("C9", "100n", 19.6, 47.7, "V5 GND")
p("R10", "10k", 32, 54.5, "LA GND")
p("R11", "10k", 32, 57, "LB GND")
chip("Q5", 181094, 13.6, 50.2, 0, "GA L_SAFE LAS_A", "AO3415")
chip("Q6", 181094, 13.6, 57.9, 0, "GB L_SAFE LAS_B", "AO3415")
p("R12", "330R", 17.35, 53.7, "GA GATE_A", 90)
p("R13", "330R", 18.8, 58.9, "GB GATE_B")
p("R14", "10k", 14, 47.1, "L_SAFE GA")
p("R15", "10k", 14, 54, "L_SAFE GB")
p("R16", "4k7", 9.2, 50.1, "LAS_A GND", 90)
p("R17", "4k7", 9.2, 57.4, "LAS_B GND", 90)
chip("J4", 131337, 4, 48.1, 90, "LAS_A GND", "PH2 / A 5V")
chip("J5", 131337, 4, 56.5, 90, "LAS_B GND", "PH2 / B 5V")
# Microcontroller, 8 MHz clock, USB device, SWD
P = 3
cpu = {
    1: "V33",
    5: "OSC_IN",
    6: "OSC_OUT",
    7: "NRST",
    12: "GND",
    13: "AVDD",
    14: "ARM_SENSE",
    18: "GND",
    19: "V33",
    28: "BOOT1",
    31: "GND",
    32: "V33",
    33: "LA",
    34: "LB",
    37: "HALL",
    38: "EXPOSE",
    41: "CAM_TRIG",
    42: "VBUS_SENSE",
    44: "DM",
    45: "DP",
    46: "SWDIO",
    47: "GND",
    48: "V33",
    49: "SWCLK",
    51: "UART_TX",
    52: "UART_RX",
    58: "PUL",
    59: "DIR",
    60: "BOOT0",
    61: "ENA",
    62: "STATUS",
    63: "GND",
    64: "V33",
}
chip("U4", 13643, 50, 39.5, 180, cpu, "STM32F107RCT6")
p("C10", "100n", 58.7, 36.4, "V33 GND", 90)
p("C11", "100n", 41.6, 36.5, "V33 GND", 90)
p("C12", "100n", 41.4, 43.1, "V33 GND", 90)
p("C13", "100n", 55.6, 47.8, "V33 GND", 180)
p("C14", "1u", 56.3, 31, "V33 GND")
p("R18", "0R", 45.4, 29.4, "V33 AVDD", 270)
p("C15", "100n", 47.4, 30.5, "AVDD GND", 90)
p("C16", "1u", 44.8, 32, "AVDD GND", 180)
chip("Y1", 2682774, 51.5, 28.4, 0, "OSC_OUT GND OSC_IN GND", "8 MHz CL20pF")
p("C17", "33p", 50, 31.3, "OSC_OUT GND", 180)
p("C18", "33p", 52.4, 25.6, "OSC_IN GND")
p("R19", "10k", 53.9, 22, "V33 NRST")
p("C19", "100n", 55.6, 27.6, "NRST GND", 90)
p("R20", "10k", 59.1, 39.3, "BOOT0 GND")
p("R21", "10k", 41.4, 39.7, "BOOT1 GND")
p("R22", "1k", 39.8, 33.5, "RUN_N ARM_SENSE")
p("R23", "1k", 60, 29.3, "STATUS LED_RUN")
chip("D8", 72038, 63.6, 32, 180, "GND LED_RUN", "RUN / AMBER")
chip("J6", 157993, 69, 67.6, 180, "V33 SWDIO GND SWCLK NRST", "PH5 / SWD")
# USB-C self-powered device. VBUS is sense/ESD reference only.
P = 4
chip(
    "J7",
    165948,
    52,
    67.85,
    0,
    dict(
        A1B12="GND",
        B1A12="GND",
        A4B9="VBUS",
        B4A9="VBUS",
        A5="CC1",
        B5="CC2",
        B7="USB_N",
        A7="USB_N",
        A6="USB_P",
        B6="USB_P",
        **{"1": "GND", "2": "GND", "3": "GND", "4": "GND"}
    ),
    "USB-C / FS",
)
p("R24", "5k1", 48.2, 62, "CC1 GND", 180)
p("R25", "5k1", 56, 62, "CC2 GND")
chip("U5", 7519, 52, 58.4, 0, "USB_N GND USB_P USB_P VBUS USB_N", "USBLC6-2SC6")
p("C20", "100n", 48.6, 57, "VBUS GND", 90)
p("R26", "4k7", 48.6, 51, "VBUS VBUS_SENSE", 90)
p("R27", "22R", 51.2, 49.5, "DM USB_N", 270)
p("R28", "22R", 52.8, 49.5, "DP USB_P", 270)
# 5V Hall input accepts open collector or 3.3/5 V via Schmitt buffer
chip("J8", 131339, 95.8, 28.5, 270, "SENS5 GND HALL_IN", "PH3 / HOME")
chip("F5", 146252, 88, 25.3, 0, "V5 SENS5", "0.50A PTC")
p("C21", "100n", 90.9, 28.6, "SENS5 GND", 270)
p("R29", "4k7", 88.2, 32, "HALL_IN V33")
p("R30", "1k", 87.3, 34.5, "HALL_IN HF", 180)
p("C22", "100n", 84.2, 37.8, "HF GND", 270)
chip("U6", 7836, 81.3, 35.7, 0, "- HF GND HALL V33", "74LVC1G17")
p("C23", "100n", 78.2, 37, "V33 GND", 270)
# 5 V current loop for opto input of camera. Exposure return is optional.
chip("J9", 160257, 95.8, 47, 270, "SENS5 CAM_OC GND EXP_IN", "PH4 / CAMERA")
chip("Q7", 20917, 88, 45, 180, "TG GND CAM_OC", "AO3400A")
p("R31", "330R", 83.2, 44, "CAM_TRIG TG")
p("R32", "10k", 85.1, 47.6, "TG GND", 270)
p("R33", "4k7", 88.2, 51.7, "EXP_IN V33")
p("R34", "1k", 87.3, 54.5, "EXP_IN EF", 180)
chip("U7", 7836, 81.3, 54.5, 0, "- EF GND EXPOSE V33", "74LVC1G17")
p("C24", "100n", 78.1, 56, "V33 GND", 270)
# Motor connector. Pin numbers follow X42S silk (V+ to T/B/L).
P = 5
chip("J2", 42376907, 76.35, 5.1, 0, "VM GND COM X_EN X_STEP X_DIR X_RX X_TX", "X42S / XH 8P")
p("R35", "0R", 68.3, 10, "COM GND", 180)
chip(
    "U8",
    1548240,
    66.8,
    23.7,
    180,
    "RUN_N ENA EN5 RUN_N PUL ST5 GND DIR5 DIR RUN_N - GND V5 V5",
    "74AHCT125",
)
p("C25", "100n", 70.3, 28.9, "V5 GND")
p("R36", "47R", 69, 18.4, "EN5 X_EN", 90)
p("R37", "47R", 66.6, 18.4, "ST5 X_STEP", 90)
p("R38", "47R", 74.8, 20.6, "DIR5 X_DIR", 90)
p("R39", "10k", 65.1, 29, "ENA GND")
p("R40", "10k", 60.5, 24.5, "PUL GND", 90)
p("R41", "10k", 67.4, 32.2, "DIR GND")
chip("U9", 23654, 83.1, 15, 180, "RUN_N UART_TX GND TX_BUF V33", "74LVC1G125")
p("C26", "100n", 85.5, 17.75, "V33 GND")
p("R42", "330R", 82.2, 10.5, "TX_BUF TTL_OUT", 90)
p("R43", "330R", 89.6, 12.2, "TTL_IN RX_IN", 270)
chip("U10", 7836, 89.8, 18, 0, "- RX_IN GND UART_RX V33", "74LVC1G17")
p("R44", "10k", 94, 15.3, "RX_IN V33", 270)
p("C27", "100n", 87, 20.8, "V33 GND")
chip("SW1", 458081, 81, 24, 0, "TTL_OUT TTL_IN X_TX X_RX", "TTL LINK x2")
P = 4
p("R45", "10k", 46.2, 48.7, "VBUS_SENSE GND", 180)
# Move the USB interface clear of the rear cover block. Keep the DP/DM pair centered.
for r, t in C.items():
    if (t["page"] == 3 and r not in ["J6", "D8", "R23", "R22"]) or r in [
        "J7",
        "U5",
        "R24",
        "R25",
        "R26",
        "R27",
        "R28",
        "R45",
        "C20",
    ]:
        t["x"] += 8
C["J6"]["x"] += 10
C["R19"].update(x=53.2, y=22.8)
C["C19"].update(x=54.6, y=26.2)
C["R40"].update(x=60.3, y=21.4)
C["R23"].update(x=70.8, y=33.4)
C["D8"].update(x=74.7, y=33.4)
C["R41"].update(x=70, y=36.5)
C["R22"].update(x=46.3, y=34.8)
HOLES = [(7, 7), (93, 7), (93, 65), (7, 65)]
