#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ADB 截图 + OCR 读取当前微信聊天内容，并追加记录到 chat_log.jsonl。

用法（对上层只需一条命令）：
    python wechat_read.py                 # 截图→OCR→打印消息→记录
    python wechat_read.py --no-save       # 只看不记录
    python wechat_read.py --json          # 输出 JSON（便于程序/大模型解析）
    python wechat_read.py --raw           # 附带打印 OCR 原始行

说明：
  - 通过 `adb exec-out screencap -p` 直接截取手机屏幕（1080x2412），清晰、稳定。
  - 界面解析规则针对微信聊天页（竖屏、无键盘或键盘未遮挡聊天区）：
      y<240            标题栏/状态栏（忽略）
      y>1980           底部输入栏（忽略；仅在键盘收起时准确）
      纯时间行          作为时间分隔符
      其余行按纵向间距 <60px 合并为一条消息气泡
  - 左右归属按气泡中心 x：>620 记为 me（右侧绿色气泡），否则 other。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import time
from pathlib import Path

try:
    import cv2
    import numpy as np
    from rapidocr_onnxruntime import RapidOCR
except ImportError as exc:  # pragma: no cover
    sys.exit(f"Missing dependency: {exc}  (pip install -r requirements.txt)")

TIME_RE = re.compile(r"^\d{1,2}:\d{2}$")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def adb_screenshot(adb: str, serial: str, out_png: Path) -> Path:
    cmd = [adb]
    if serial:
        cmd += ["-s", serial]
    cmd += ["exec-out", "screencap", "-p"]
    with out_png.open("wb") as f:
        r = subprocess.run(cmd, stdout=f, stderr=subprocess.PIPE, timeout=25)
    if r.returncode != 0 or out_png.stat().st_size < 5000:
        raise RuntimeError(f"adb screencap failed: {r.stderr.decode('utf-8', 'replace')[:200]}")
    return out_png


def joins(lines: list[str]) -> str:
    out = ""
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        if out and not CJK_RE.search(out[-1]) and not CJK_RE.search(ln[0]):
            out += " " + ln
        else:
            out += ln
    return out


def parse_chat(img_path: Path, engine: RapidOCR,
               header_h: int = 240, input_y: int = 1980,
               min_score: float = 0.6, gap: int = 60) -> list[dict]:
    img = cv2.imread(str(img_path))
    if img is None:
        raise RuntimeError(f"cannot read {img_path}")
    h, w = img.shape[:2]
    result, _ = engine(img)
    items = []
    for box, txt, score in (result or []):
        if float(score) < min_score or not str(txt).strip():
            continue
        xs = [int(p[0]) for p in box]
        ys = [int(p[1]) for p in box]
        items.append({"x0": min(xs), "x1": max(xs), "y0": min(ys), "y1": max(ys),
                      "text": str(txt).strip(), "score": round(float(score), 2)})
    items.sort(key=lambda it: (it["y0"], it["x0"]))

    # 0) 忽略右上角微信悬浮小窗（带独立输入框和“发送”按钮，会遮挡/混入聊天内容）
    overlay = any(it["text"].strip() == "发送" and it["y1"] < 460 and it["x0"] > 700 for it in items)
    if overlay:
        items = [it for it in items if not (it["x0"] > 560 and it["y1"] < 450)]

    # 1) 如果输入法键盘已弹出（底部出现 123/符/发送 等按键），聊天区被压缩，
    #    键盘按键的 OCR 不能被当成消息气泡，动态把下边界收窄到键盘顶部。
    kb_open = any(it["y0"] > 2050 and it["text"].strip() in
                  {"发送", "123", "符", "中/英", "重输"} for it in items)
    if kb_open:
        input_y = min(input_y, 1630)

    # 2) 过滤标题栏与输入栏
    items = [it for it in items if it["y1"] > header_h and it["y0"] < input_y]

    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    green_mask = ((hsv[:, :, 0] > 35) & (hsv[:, :, 0] < 90) &
                  (hsv[:, :, 1] > 80) & (hsv[:, :, 2] > 150))

    # 2) 先分离居中的纯时间行，再按纵向间距合并气泡
    entries: list[dict] = []
    buf: list[dict] = []

    def flush():
        nonlocal buf
        if not buf:
            return
        buf.sort(key=lambda it: it["y0"])
        lines = [b["text"] for b in buf]
        x0 = min(b["x0"] for b in buf)
        x1 = max(b["x1"] for b in buf)
        y0 = min(b["y0"] for b in buf)
        y1 = max(b["y1"] for b in buf)
        # 右侧绿色气泡是“我”发的；白色/左侧是对方
        gfrac = float(green_mask[y0:y1, x0:x1].mean())
        entries.append({"side": "me" if gfrac > 0.25 else "other",
                        "text": joins(lines), "x0": x0, "x1": x1,
                        "y0": y0, "y1": y1, "green": round(gfrac, 2)})
        buf = []

    for it in items:
        if TIME_RE.match(it["text"]) and 350 < (it["x0"] + it["x1"]) / 2 < 730 and it["x1"] - it["x0"] < 180:
            flush()
            entries.append({"side": "time", "time": it["text"]})
            continue
        if buf and it["y0"] - max(b["y1"] for b in buf) > gap:
            flush()
        buf.append(it)
    flush()
    return entries


def main():
    ap = argparse.ArgumentParser(description="Read WeChat chat via ADB screenshot + OCR")
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--json", action="store_true", help="print machine-readable JSON only")
    ap.add_argument("--raw", action="store_true", help="also print raw OCR lines")
    ap.add_argument("--no-save", action="store_true", help="do not append chat_log")
    ap.add_argument("--image", help="读取已有截图而不是现截（调试用）")
    ap.add_argument("--header-h", type=int, default=240)
    ap.add_argument("--input-y", type=int, default=1980)
    args = ap.parse_args()

    root = Path(__file__).resolve().parent
    cfg = json.loads((root / args.config).read_text(encoding="utf-8"))
    frames = root / "frames"
    frames.mkdir(exist_ok=True)
    out_png = frames / "last_chat.png"

    if args.image:
        out_png = Path(args.image)
    else:
        adb = str((root / cfg.get("adb_path", "../tools/scrcpy-win64-v5.1/adb.exe")).resolve())
        adb_screenshot(adb, cfg.get("adb_serial", ""), out_png)

    engine = RapidOCR()
    entries = parse_chat(out_png, engine, header_h=args.header_h, input_y=args.input_y)

    if args.raw:
        img = cv2.imread(str(out_png))
        res, _ = engine(img)
        for box, txt, score in (res or []):
            print(f"[raw] {float(score):.2f} y={int(box[0][1])} x={int(box[0][0])} | {txt}")

    if args.json:
        print(json.dumps({"image": str(out_png), "entries": entries}, ensure_ascii=False))
    else:
        cur_time = ""
        for e in entries:
            if e["side"] == "time":
                cur_time = e["time"]
                print(f"--- {cur_time} ---")
            else:
                tag = "我" if e["side"] == "me" else "对方"
                print(f"[{tag}] {e['text']}")

    if not args.no_save:
        rec = {
            "ts": dt.datetime.now().isoformat(timespec="seconds"),
            "image": out_png.name,
            "entries": entries,
        }
        with (root / cfg.get("chat_log", "chat_log.jsonl")).open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
