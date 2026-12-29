"""Opto3D controller Rev C. PCB coordinates in mm from top left, positive down."""

from pathlib import Path
import sys, math, json
from records import *

ROOT = Path(__file__).resolve().parents[1]
NAME = "Opto3D_Hand_C"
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
        "10k": 17414,
        "1k": 17513,
        "100k": 149504,
        "4k7": 17673,
        "22k": 17560,
        "330R": 17630,
        "470R": 17710,
        "100n": 49678,
        "10u": 15850,
        "100u/25V": 44589,
    }
    put(r, table[part], x, y, deg, ns, part, section)


def chip(ref, id, x, y, deg, nets, txt=None):
    put(ref, id, x, y, deg, nets, txt, P)


def p(ref, val, x, y, nets, ang=0):
    rc(ref, val, x, y, nets, ang, P)


# DC5521, 3S protected pack. The four shell tabs are pad 2. 4 = centre.
P = 1
chip("J1", 2847175, 18, 7.90, 0, {4: "BAT", 2: "GND", 3: "GND"}, "DC5521 / + CENTRE")
chip("F1", 19078755, 29.05, 7, 0, "BAT FUSED", "3A PTC")
chip("Q1", 5261064, 40.4, 6.35, 0, "REV_G FUSED V12", "AOD4185")
p("R1", "10k", 40.8, 12.45, "REV_G GND")
chip("D1", 124196, 39.4, 15.8, 0, "V12 REV_G", "12V Zener")
chip("D2", 357961, 32.5, 14.1, 180, "V12 GND", "SMBJ15A")
p("C1", "100u/25V", 25.4, 16.1, "V12 GND", 180)
chip("U1", 111280, 39, 20.95, 0, "V12 GND V5", "K7805-1000R3")
p("C3", "10u", 31.6, 22.9, "V12 GND", 90)
p("C4", "10u", 46.6, 22.6, "V5 GND", 90)
chip("F2", 142805, 51.4, 15.7, 0, "V12 MOT_F", "1.5A PTC")
chip("K2", 53562, 54.9, 6.85, 0, {1: "K_ON", 2: "K_RET", 3: "VM", 4: "MOT_F"}, "HF32F-G / 12V")
chip("D4", 357961, 62, 15.05, 0, "VM GND", "SMBJ15A")
p("C2", "100u/25V", 69, 14.25, "VM GND")
# Separate coil return, open without 3.3V. Releasing either safety contact breaks the hold circuit.
P = 2
chip("J3", 131342, 4.4, 21.6, 90, "STOP_IN STOP_DOOR STOP_DOOR LOOP_OK LOOP_OK K_ON", "PH6 / SAFETY")
chip("F3", 146252, 10.2, 15.2, 0, "V12 STOP_IN", "0.50A PTC")
chip(
    "K1",
    28089,
    19.4,
    25.25,
    90,
    {1: "K_ON", 16: "K_RET", 4: "LOOP_OK", 8: "K_ON", 13: "L_FUSE", 9: "L_SAFE"},
    "G5V-2 DC12",
)
chip("D6", 2905650, 15.35, 16.4, 0, "K_ON K_RET", "1N5819W")
chip("D3", 2905650, 45.7, 14.15, 180, "K_ON K_RET", "1N5819W")
chip("Q3", 20917, 20.0, 15.45, 0, "V33 GND K_RET", "AO3400A")
p("R4", "10k", 20, 18.6, "V33 GND")
chip("F4", 146252, 51.5, 22.5, 0, "V5 L_FUSE", "0.50A PTC")
# Read actual switched laser rail, do not tie battery 5V to the Blue Pill.
chip("U2", 5352, 27.0, 54.7, 0, "ARM_LED GND GND RUN_N", "EL817C")
p("R6", "1k", 22.35, 55.7, "L_SAFE ARM_LED", 90)
p("R8", "10k", 33.9, 53.9, "RUN_N V33")
p("R9", "1k", 28.9, 62.1, "L_SAFE IND")
chip("D7", 84256, 34, 62.1, 0, "GND IND", "ARM RED")
# Two optocoupler LEDs connected anti-parallel. R11 diverts leakage with one GPIO floating.
P = 3
chip("U3", 5352, 10.8, 53.8, 180, "L_AX LB GND GATE_A", "EL817C")
chip("U4", 5352, 17.95, 53.8, 180, "LB L_AX GND GATE_B", "EL817C")
p("R10", "470R", 34.2, 57.9, "LA L_AX")
p("R11", "10k", 4.5, 53.5, "L_AX LB")
chip("Q5", 181094, 15.5, 62, 0, "GATE_A L_SAFE LAS_A", "AO3415")
chip("Q6", 181094, 23.1, 62, 0, "GATE_B L_SAFE LAS_B", "AO3415")
p("R14", "4k7", 11.7, 60.7, "L_SAFE GATE_A", 90)
p("R15", "4k7", 19.25, 61, "L_SAFE GATE_B", 90)
p("R16", "4k7", 13.5, 67, "LAS_A GND", 90)
p("R17", "4k7", 22.7, 67, "LAS_B GND", 90)
chip("J4", 131337, 18, 67.6, 180, "LAS_A GND", "PH2 / A 5V")
chip("J5", 131337, 27.3, 67.6, 180, "LAS_B GND", "PH2 / B 5V")
# Plug-in MCU. Main USB connector exposed on the left. Leave module 5V unconnected.
P = 4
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
    "VBAT": "V33",
    "PA4": "ADC_VM",
    "PB1": "RUN_N",
    "PB12": "LA",
    "PB13": "LB",
    "PA0": "HALL",
    "PA1": "EXPOSE",
    "PA8": "CAM_TRIG",
    "PA2": "UART_TX",
    "PA3": "UART_RX",
}


def rowmap(row):
    return {i + 1: io[name] for i, name in enumerate(row) if name in io}


chip("H1", 50984, BX, BY - 7.62, 0, rowmap(TOP_ROW), "TOP 1x20 F")
chip("H2", 50984, BX, BY + 7.62, 0, rowmap(BOT_ROW), "LOWER 1x20 F")
P = 1
p("R20", "100k", 60, 22.6, "VM ADC_VM", 90)
p("R21", "22k", 56, 25.4, "ADC_VM GND", 90)
p("C11", "100n", 61, 26.4, "ADC_VM GND", 0)
P = 4
# TTL only. Pull /OE high until the laser relay contact is closed.
chip("J2", 42376907, 76.35, 5.1, 0, "VM GND - - - - X_RX X_TX", "X42S XH 8P")
chip(
    "U5",
    7661,
    75.6,
    22.75,
    180,
    "RUN_N UART_TX TX_BUF RUN_N RX_IN UART_RX GND HALL H_IN GND EXPOSE E_IN GND V33",
    "SN74LVC125A",
)
p("C12", "100n", 83, 25.55, "V33 GND")
p("R42", "330R", 81.8, 13.1, "TX_BUF X_RX", 90)
p("R43", "1k", 86.2, 13.1, "X_TX RX_IN", 270)
p("R44", "10k", 66, 25, "UART_RX V33", 90)
p("R45", "100k", 75.9, 14, "RX_IN GND", 90)
# Feedback lines accept 0..5 V; unidirectional camera drive.
P = 5
chip("J8", 131339, 95.8, 24.8, 270, "SENS5 GND HALL_IN", "PH3 / HOME")
chip("F5", 146252, 89.3, 19.3, 0, "V5 SENS5", "0.50A PTC")
p("C21", "100n", 89.6, 23.8, "SENS5 GND", 180)
p("R29", "4k7", 95.8, 31.4, "HALL_IN SENS5")
p("R30", "1k", 88.4, 29.1, "HALL_IN H_IN", 180)
chip("J9", 160257, 95.8, 53.8, 270, "SENS5 CAM_OC GND EXP_IN", "PH4 / CAMERA")
chip("Q7", 20917, 87.6, 53.1, 180, "TG GND CAM_OC", "AO3400A")
p("R31", "330R", 78, 54, "CAM_TRIG TG")
p("R32", "10k", 82.9, 54.6, "TG GND", 270)
p("R33", "4k7", 86.7, 60.7, "EXP_IN SENS5")
p("R34", "1k", 90.6, 57, "EXP_IN E_IN", 90)
HOLES = [(7, 7), (93, 7), (93, 65), (7, 65)]
