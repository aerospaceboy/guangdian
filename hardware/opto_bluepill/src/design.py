"""Opto3D controller Rev B. PCB coordinates in mm from top left, positive down."""

from pathlib import Path
import sys, math, json
from records import *

ROOT = Path(__file__).resolve().parents[1]
NAME = "Opto3D_BluePill_B"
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
chip("U1", 111280, 29.8, 21.35, 0, "V12 GND V5", "K7805-1000R3")
p("C3", "10u", 22.5, 22.6, "V12 GND", 90)
p("C4", "10u", 37.1, 21.7, "V5 GND", 90)
p("C5", "100n", 37, 26.5, "V5 GND", 90)
# The Blue Pill has its own 3V3 regulator. Feed 5V via removable R18.
chip("F6", 146252, 42.3, 23.1, 0, "V5 BP_FUSED", "0.5A PTC")
chip("D9", 2905650, 48, 23.1, 180, "BP_SRC BP_FUSED", "1N5819W")
p("R18", "0R", 52.9, 23.1, "BP_SRC BP_5V")
p("C6", "1u", 56.8, 23.1, "BP_5V GND")
p("C7", "1u", 39.8, 27, "V33 GND")
p("C8", "10u", 72, 53.3, "BP_5V GND")
p("R5", "1k", 53.7, 27, "V33 LED_PWR")
chip("D5", 72043, 57.0, 27, 0, "GND LED_PWR", "PWR / GREEN")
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
p("R6", "4k7", 22.75, 40.2, "K_ON ARM_BASE")
chip("Q4", 20526, 26.7, 41.2, 180, "ARM_BASE GND RUN_N", "MMBT3904")
p("R7", "100k", 23.2, 43, "ARM_BASE GND")
p("R8", "10k", 27.6, 44.6, "RUN_N V5")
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
# Blue Pill viewed from above. Socket pin 1 is the USB end on both rows.
P = 3
BX = 57.6
BY = 40.3
TOP_ROW = (
    "GND GND 3V3 NRST PB11 PB10 PB1 PB0 PA7 PA6 PA5 PA4 PA3 PA2 PA1 PA0 PC15 PC14 PC13 VBAT".split()
)
BOT_ROW = (
    "PB12 PB13 PB14 PB15 PA8 PA9 PA10 PA11 PA12 PA15 PB3 PB4 PB5 PB6 PB7 PB8 PB9 5V GND 3V3".split()
)
io = {
    "GND": "GND",
    "3V3": "V33",
    "5V": "BP_5V",
    "VBAT": "VBAT",
    "PB1": "ARM_SENSE",
    "PB12": "LA",
    "PB13": "LB",
    "PA0": "HALL",
    "PA1": "EXPOSE",
    "PA8": "CAM_TRIG",
    "PA2": "UART_TX",
    "PA3": "UART_RX",
    "PB6": "PUL",
    "PB7": "DIR",
    "PB8": "ENA",
    "PB9": "STATUS",
    "PA9": "PC_TX",
    "PA10": "PC_RX",
}


def rowmap(row):
    return {i + 1: io[name] for i, name in enumerate(row) if name in io}


chip("H1", 50984, BX, BY - 7.62, 0, rowmap(TOP_ROW), "TOP   1x20 F")
chip("H2", 50984, BX, BY + 7.62, 0, rowmap(BOT_ROW), "LOWER   1x20 F")
p("R19", "0R", 85.35, 25.5, "V33 VBAT", 90)
p("C10", "100n", 39.7, 25.2, "V33 GND")
p("C11", "100n", 79.3, 53.65, "V33 GND")
chip("U11", 7836, 46.4, 26.6, 0, "- RUN_N GND ARM_BUF V33", "74LVC1G17")
p("C12", "100n", 43.3, 26.8, "V33 GND", 90)
p("R22", "1k", 50.2, 27.5, "ARM_BUF ARM_SENSE")
P = 4
p("R23", "1k", 70.3, 58.6, "STATUS LED_RUN")
chip("D8", 72038, 74, 58.6, 0, "GND LED_RUN", "RUN / AMBER")
P = 3
# CH340N powered only from PC VBUS. TXU0202: A=3.3 V, B=USB.
chip("U4", 2977777, 59.615, 55.78, 180, "USB_P USB_N GND - VBUS HOST_TX HOST_RX CH_V3", "CH340N")
chip("U2", 5186957, 50.6, 56.9, 90, "HOST_TX GND V33 PC_RX PC_TX V33 VBUS HOST_RX", "TXU0202DCUR")
p("C13", "100n", 50.5, 53.75, "V33 GND")
p("C14", "100n", 50.5, 60.15, "VBUS GND")
p("C15", "100n", 63.8, 56.55, "CH_V3 GND", 270)
p("C16", "100n", 55.3, 58.85, "VBUS GND", 90)
p("R20", "10k", 46.65, 54.5, "PC_RX V33", 270)
p("R21", "10k", 53.45, 56.6, "HOST_RX VBUS", 270)
P = 4
chip(
    "J7",
    165948,
    60,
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
    "USB-C / SERIAL",
)
p("R24", "5k1", 55.85, 61.4, "CC1 GND", 180)
p("R25", "5k1", 65.1, 61.6, "CC2 GND")
chip("U5", 7519, 60.25, 61.48, 0, "USB_N GND USB_P USB_P VBUS USB_N", "USBLC6-2SC6")
p("C20", "100n", 65.8, 58.2, "VBUS GND", 90)
# 5V Hall input accepts open collector or 3.3/5 V via Schmitt buffer
chip("J8", 131339, 95.8, 24.8, 270, "SENS5 GND HALL_IN", "PH3 / HOME")
chip("F5", 146252, 89.3, 23.9, 0, "V5 SENS5", "0.50A PTC")
p("C21", "100n", 90.5, 26.7, "SENS5 GND", 180)
p("R29", "4k7", 95.8, 31.85, "HALL_IN V33")
p("R30", "1k", 88.7, 28.85, "HALL_IN HF", 180)
p("C22", "100n", 92.5, 31.75, "HF GND", 270)
chip("U6", 7836, 89.1, 31.8, 0, "- HF GND HALL V33", "74LVC1G17")
p("C23", "100n", 86.1, 31.8, "V33 GND", 270)
# 5 V current loop for opto input of camera. Exposure return is optional.
chip("J9", 160257, 95.8, 53.8, 270, "SENS5 CAM_OC GND EXP_IN", "PH4 / CAMERA")
chip("Q7", 20917, 88, 50.6, 180, "TG GND CAM_OC", "AO3400A")
p("R31", "330R", 83, 54, "CAM_TRIG TG")
p("R32", "10k", 86.4, 54.6, "TG GND", 270)
p("R33", "4k7", 89.5, 57.5, "EXP_IN V33")
p("R34", "1k", 86.6, 60, "EXP_IN EF", 180)
chip("U7", 7836, 81.8, 60.3, 0, "- EF GND EXPOSE V33", "74LVC1G17")
p("C24", "100n", 78.4, 61.1, "V33 GND", 270)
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
p("C25", "100n", 73.2, 26.2, "V5 GND", 90)
p("R36", "47R", 69, 18.4, "EN5 X_EN", 90)
p("R37", "47R", 66.6, 18.4, "ST5 X_STEP", 90)
p("R38", "47R", 74.8, 20.6, "DIR5 X_DIR", 90)
p("R39", "10k", 60.3, 26.2, "ENA GND")
p("R40", "10k", 60.3, 21.4, "PUL GND", 90)
p("R41", "10k", 75.8, 26.1, "DIR GND", 90)
chip("U9", 23654, 83.1, 15, 180, "RUN_N UART_TX GND TX_BUF V33", "74LVC1G125")
p("C26", "100n", 85.95, 16.6, "V33 GND", 90)
p("R42", "330R", 82.2, 10.5, "TX_BUF TTL_OUT", 90)
p("R43", "330R", 89.6, 12.2, "TTL_IN RX_IN", 270)
chip("U10", 7836, 89.8, 18, 0, "- RX_IN GND UART_RX V33", "74LVC1G17")
p("R44", "10k", 94, 15.3, "RX_IN V33", 270)
p("C27", "100n", 87, 20.8, "V33 GND")
chip("SW1", 458081, 80.8, 22.5, 0, "TTL_OUT TTL_IN X_TX X_RX", "TTL LINK x2")
HOLES = [(7, 7), (93, 7), (93, 65), (7, 65)]
