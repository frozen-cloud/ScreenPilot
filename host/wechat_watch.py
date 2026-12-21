#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""微信新消息监听：每 1s ADB 截屏，截图哈希变化才 OCR；
发现「对方」发来新消息就打印并退出，交给上层回复。

用法：
    python wechat_watch.py                 # 持续监听，默认 120s 超时
    python wechat_watch.py --timeout 90
    python wechat_watch.py --json          # 检测到新消息输出 JSON
退出码：0=检测到新消息，2=超时无新消息。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

from wechat_read import adb_screenshot, parse_chat
from rapidocr_onnxruntime import RapidOCR


def screenshot_bytes(adb: str, serial: str, tmp: Path) -> bytes:
    adb_screenshot(adb, serial, tmp)
    return tmp.read_bytes()


def messages(entries: list[dict]) -> list[dict]:
    return [{"side": e["side"], "text": e["text"]} for e in entries if e["side"] in ("me", "other")]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--interval", type=float, default=1.0)
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--header-h", type=int, default=240)
    ap.add_argument("--input-y", type=int, default=1980)
    args = ap.parse_args()

    root = Path(__file__).resolve().parent
    cfg = json.loads((root / args.config).read_text(encoding="utf-8"))
    frames = root / "frames"
    frames.mkdir(exist_ok=True)
    tmp = frames / "watch.png"
    adb = str((root / cfg.get("adb_path", "../tools/scrcpy-win64-v5.1/adb.exe")).resolve())
    serial = cfg.get("adb_serial", "")

    engine = RapidOCR()
    start = time.time()

    # 基线：先截一张，记录哈希与最后一条消息
    base = screenshot_bytes(adb, serial, tmp)
    base_hash = hashlib.md5(base).hexdigest()
    prev_msgs = messages(parse_chat(tmp, engine, header_h=args.header_h, input_y=args.input_y))

    while time.time() - start < args.timeout:
        time.sleep(args.interval)
        try:
            cur = screenshot_bytes(adb, serial, tmp)
        except Exception as exc:  # ADB 瞬时失败不退出
            print(f"[watch] screenshot error: {exc}", file=sys.stderr)
            continue
        h = hashlib.md5(cur).hexdigest()
        if h == base_hash:
            continue

        # 哈希变化：OCR 解析，只看最后一条是否变成对方的新消息
        try:
            cur_msgs = messages(parse_chat(tmp, engine, header_h=args.header_h, input_y=args.input_y))
        except Exception as exc:
            print(f"[watch] ocr error: {exc}", file=sys.stderr)
            continue
        base_hash = h
        if not cur_msgs:
            prev_msgs = cur_msgs
            continue
        last = cur_msgs[-1]
        prev_last = prev_msgs[-1] if prev_msgs else None
        if last["side"] == "other" and last != prev_last:
            out = {"new": last["text"], "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                   "elapsed": round(time.time() - start, 1), "tail": cur_msgs[-5:]}
            if args.json:
                print(json.dumps(out, ensure_ascii=False))
            else:
                print(f"[对方] {last['text']}")
            return 0
        prev_msgs = cur_msgs

    print(f"[watch] timeout {args.timeout:.0f}s, no new message", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
