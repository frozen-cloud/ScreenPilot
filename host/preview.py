#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Live camera preview for BlueHIDFlow (USB serial).

Usage:
  python preview.py                       # show live frames
  python preview.py --set aec=0 aec_value=200 brightness=-1
  python preview.py --shot out.jpg        # grab one frame and exit

Keys in preview window:
  ESC/q  quit          s  save snapshot to frames/
  [ / ]  exposure (aec_value) down/up
  , / .  brightness down/up
  - / =  contrast down/up

The overlay shows a live sharpness score (Laplacian variance):
  < 30   blurry (not readable)
  30-80  readable but soft
  > 80   good       > 150 very sharp
"""

import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np

from wechat_reply import Device, rotate_frame, sharpness_score


def decode(jpeg: bytes, rotate: int = 180):
    img = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is not None:
        img = rotate_frame(img, rotate)
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--set", nargs="*", default=[], help="sensor params, e.g. aec=0 aec_value=200")
    ap.add_argument("--shot", help="capture a single frame to this path and exit")
    args = ap.parse_args()

    root = Path(__file__).resolve().parent
    cfg = json.loads((root / args.config).read_text(encoding="utf-8"))
    rotate = int(cfg.get("rotate", 180))
    dev = Device(cfg.get("port", "COM10"), cfg.get("baud", 115200))

    params = {}
    for item in args.set:
        k, v = item.split("=", 1)
        params[k] = int(v)
    if params:
        dev.command("CAM_SET", params)

    if args.shot:
        jpeg = dev.capture(20)
        dev.close()
        if not jpeg:
            raise SystemExit("capture failed")
        Path(args.shot).write_bytes(jpeg)
        img = decode(jpeg, rotate)
        lap = sharpness_score(img) if img is not None else float("nan")
        print("saved", args.shot, len(jpeg), "bytes sharpness", round(lap, 1))
        return

    (root / "frames").mkdir(exist_ok=True)
    aec_value = params.get("aec_value", 700)
    brightness = params.get("brightness", 0)
    contrast = params.get("contrast", 0)
    win = "BlueHIDFlow preview"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)

    try:
        while True:
            jpeg = dev.capture(20)
            if not jpeg:
                time.sleep(0.5)
                continue
            frame = decode(jpeg, rotate)
            if frame is None:
                continue
            h, w = frame.shape[:2]
            scale = 800 / w
            view = cv2.resize(frame, (int(w * scale), int(h * scale)))
            lap = sharpness_score(view)
            level = "BLURRY" if lap < 30 else ("SOFT" if lap < 80 else "GOOD")
            color = (0, 0, 255) if lap < 30 else ((0, 165, 255) if lap < 80 else (0, 200, 0))
            cv2.putText(view, f"SHARP {lap:.0f} {level}",
                        (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.75, color, 2)
            cv2.putText(view, f"aec_value={aec_value} brightness={brightness} contrast={contrast}",
                        (8, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 0), 1)
            cv2.imshow(win, view)
            key = cv2.waitKey(1) & 0xFF
            if key in (27, ord("q")):
                break
            elif key == ord("s"):
                name = root / "frames" / f"snap_{int(time.time())}.jpg"
                name.write_bytes(jpeg)
                print("saved", name)
            elif key in (ord("["), ord("]")):
                aec_value = max(0, aec_value + (-25 if key == ord("[") else 25))
                dev.command("CAM_SET", {"aec": 0, "aec_value": aec_value})
            elif key in (ord(","), ord(".")):
                brightness = max(-2, min(2, brightness + (-1 if key == ord(",") else 1)))
                dev.command("CAM_SET", {"brightness": brightness})
            elif key in (ord("-"), ord("=")):
                contrast = max(-2, min(2, contrast + (-1 if key == ord("-") else 1)))
                dev.command("CAM_SET", {"contrast": contrast})
    finally:
        dev.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
