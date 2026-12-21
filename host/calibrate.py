#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Coordinate calibration helper for BlueHIDFlow USB HID.

Examples:
  python calibrate.py --capture                 # save one camera frame to frames/
  python calibrate.py --tap 540 2210            # tap one point
  python calibrate.py --grid 1080 2400          # tap a 5x5 grid, 2s apart
"""
import argparse
import base64
import json
import sys
import time
from pathlib import Path

try:
    import serial
except ImportError:
    sys.exit("pip install pyserial")


def send(ser, action, params=None):
    cmd = {"action": action, "params": params or {}, "message_id": str(int(time.time() * 1000))}
    ser.write((json.dumps(cmd) + "\n").encode())
    ser.flush()


def read_event(ser, timeout=20):
    deadline = time.time() + timeout
    while time.time() < deadline:
        raw = ser.readline()
        if not raw:
            continue
        line = raw.decode("utf-8", "replace").strip()
        if line.startswith("IMG:"):
            return "IMG", base64.b64decode(line[4:])
        if line.startswith("ACK:"):
            try:
                return "ACK", json.loads(line[4:])
            except Exception:
                pass
    return "TIMEOUT", None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM10")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--capture", action="store_true")
    ap.add_argument("--tap", nargs=2, type=int, metavar=("X", "Y"))
    ap.add_argument("--grid", nargs=2, type=int, metavar=("W", "H"))
    args = ap.parse_args()

    ser = serial.Serial(args.port, args.baud, timeout=2)
    time.sleep(0.3)

    if args.capture:
        send(ser, "CAPTURE")
        kind, payload = read_event(ser, 25)
        if kind == "IMG":
            out = Path("frames")
            out.mkdir(exist_ok=True)
            p = out / f"cal_{int(time.time() * 1000)}.jpg"
            p.write_bytes(payload)
            print(f"saved {p} ({len(payload)} bytes)")
        else:
            print(f"capture failed: {kind}")

    if args.tap:
        send(ser, "TAP", {"x": args.tap[0], "y": args.tap[1]})
        print("ACK:", read_event(ser, 10))

    if args.grid:
        w, h = args.grid
        for row in range(1, 5):
            for col in range(1, 5):
                x, y = col * w // 5, row * h // 5
                print(f"tapping ({x}, {y}) - watch the phone")
                send(ser, "TAP", {"x": x, "y": y})
                read_event(ser, 8)
                time.sleep(1.5)

    ser.close()


if __name__ == "__main__":
    main()
