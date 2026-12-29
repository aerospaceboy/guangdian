"""Opto3D controller Rev E. PCB coordinates in mm from top left, positive down."""

from pathlib import Path
import sys, math, json
from records import *

ROOT = Path(__file__).resolve().parents[1]
NAME = "Opto3D_Switch_E"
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
# Board-mounted maintained slide switch. Gate J1 externally via a safety-rated cutoff.
chip("F3", 146252, 18.2, 16.9, 180, "V12 SW_FEED", "0.50A PTC")
chip("SW1", 2848932, 7.4, 22.5, 270, "SW_FEED K_ON - GND GND", "SS-12F23-G040")
chip("K2", 53562, 54.9, 6.85, 0, {1: "K_ON", 2: "GND", 3: "SW12", 4: "V12"}, "HF32F-G / 12V")
chip("D3", 2905650, 46.8, 14.4, 180, "K_ON GND", "1N5819W")
# The relay switches the motor and the converter input together.
chip("F2", 142805, 68, 10.95, 0, "SW12 VM", "1.5A PTC")
chip("D4", 357961, 68.5, 16.5, 0, "VM GND", "SMBJ15A")
p("C2", "100u/25V", 75.4, 15, "VM GND")
P = 2
chip("U1", 111280, 38, 20.6, 0, "SW12 GND V5", "K7805-1000R3")
p("C3", "10u", 30, 23.5, "SW12 GND", 90)
p("C4", "10u", 46.4, 23.1, "V5 GND", 90)
chip("F4", 146252, 21.8, 25.5, 180, "V5 L_SAFE", "0.50A PTC")
p("R9", "1k", 25.3, 56.5, "L_SAFE IND")
chip("D7", 84256, 29.7, 56.5, 0, "GND IND", "5V RED")
# Isolate the supply input of the module from downstream 5 V loads.
chip("F6", 146252, 71.8, 59.6, 0, "V5 BP_FUSED", "0.50A PTC")
chip("D9", 2905650, 77.9, 59.6, 180, "BP_5V BP_FUSED", "1N5819W")
p("C8", "10u", 76.6, 53.7, "BP_5V GND")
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
# Plug-in MCU. Battery-powered module. A USB adapter that blocks host VBUS is required.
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
    "5V": "BP_5V",
    "PB12": "LA",
    "PB13": "LB",
    "PA2": "UART_TX",
    "PA3": "UART_RX",
}


def rowmap(row):
    return {i + 1: io[name] for i, name in enumerate(row) if name in io}


chip("H1", 50984, BX, BY - 7.62, 0, rowmap(TOP_ROW), "TOP 1x20 F")
chip("H2", 50984, BX, BY + 7.62, 0, rowmap(BOT_ROW), "LOWER 1x20 F")
P = 2
p("R20", "100k", 62, 22.1, "VM ADC_VM", 90)
p("R21", "22k", 56, 25.4, "ADC_VM GND", 90)
p("C11", "100n", 61, 26.6, "ADC_VM GND", 0)
P = 4
# TTL only. Tie the two unused inputs low and disable their outputs.
chip("J2", 42376907, 76.35, 5.1, 0, "VM GND - - - - X_RX X_TX", "X42S XH 8P")
chip(
    "U5",
    7661,
    84.2,
    24.0,
    180,
    "GND UART_TX TX_BUF GND RX_IN UART_RX GND - GND V33 - GND V33 V33",
    "SN74LVC125A",
)
p("C12", "100n", 90.7, 26.3, "V33 GND", 90)
p("R42", "330R", 81.8, 13.1, "TX_BUF X_RX", 90)
p("R43", "1k", 86.2, 13.1, "X_TX RX_IN", 270)
p("R44", "10k", 73, 24.8, "UART_TX V33", 90)
p("R45", "100k", 90.3, 17.5, "RX_IN GND", 90)
HOLES = [(7, 7), (93, 7), (93, 65), (7, 65)]
