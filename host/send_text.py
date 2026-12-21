#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一条命令完成：点输入框聚焦 → 清空残留 → 拼音输入选字 → 回车发送。

对上层（人或大模型）只有一条指令：

    python send_text.py "床前明月光，疑是地上霜。"

全部流程在固件的一条 SEND_MESSAGE 命令内完成（一次串口往返，纯 BLE HID，不看屏幕/不用 ADB）：

  1. HID TAP input_point       聚焦微信输入框（(486,2280) 键盘弹出/收起两种状态都安全）
  2. BACKSPACE x N             清空输入框残留（clear_backspaces，默认 20）
  3. INPUT 每段拼音 + SPACE     中文按标点分句转拼音，每段后按空格选第一个候选
  4. ENTER（或 tap 模式点发送按钮）

拟人节奏（全部在固件内随机，无固定周期）：
  鼠标移动包 35-60ms、按键间隔 25-60ms、点击按住 45-90ms、
  动作之间 300-500ms、发送后立即返回（不再干等 500-900ms）。
ADB 仅用于 wechat_read.py 截图读取聊天内容，不参与发送。

注意/约束：
  - 手机微信必须停在聊天页，输入法必须是“中文拼音”状态。
  - 纯英文/数字文本直接按键盘输入，不转拼音。
  - 中文标点会被去掉（微信候选栏不支持直接出标点）。
  - 选字只按第一个候选：多音字/生僻词可能出错；可用 --max-chars 缩短每段长度。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

from wechat_reply import Device

try:
    from pypinyin import lazy_pinyin
except ImportError:
    lazy_pinyin = None

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
SPLIT_RE = re.compile(r"[\s,，。.、!！?？;；:：\"'“”‘’（）()《》<>—\-~·…]+")


def plan_chunks(text: str, max_chars: int = 10) -> list[str]:
    """把文本变成依次输入的字符串列表：中文按标点分句转无空格拼音，ASCII 原样。"""
    text = text.strip()
    if not text:
        return []
    if not CJK_RE.search(text):
        return [text]

    chunks: list[str] = []
    for clause in SPLIT_RE.split(text):
        if not clause:
            continue
        if not CJK_RE.search(clause):
            if clause.strip():
                chunks.append(clause.strip())
            continue
        if lazy_pinyin is None:
            raise RuntimeError("缺少 pypinyin：请先 pip install pypinyin")
        buf: list[str] = []
        for ch in clause:
            buf.append(ch)
            if len(buf) >= max_chars:
                chunks.append("".join(lazy_pinyin("".join(buf))))
                buf = []
        if buf:
            chunks.append("".join(lazy_pinyin("".join(buf))))
    return chunks


def send_message(dev: Device | None, text: str, cfg: dict, *,
                 clear: int | None = None, dry_run: bool = False,
                 max_chars: int = 10, send_mode: str | None = None,
                 focus_wait: int | None = None) -> bool:
    """整条流程 = 固件 SEND_MESSAGE 一条命令（纯 HID 聚焦/输入/发送）。返回是否成功。"""
    chunks = plan_chunks(text, max_chars)
    if not chunks:
        print("empty text, nothing to send")
        return False

    mode = send_mode or cfg.get("send_mode", "enter")
    clear_n = cfg.get("clear_backspaces", 20) if clear is None else int(clear)
    ix, iy = cfg.get("input_point", [486, 2280])
    sx, sy = cfg.get("send_point", [985, 2267])

    params: dict = {
        "focus": [ix, iy],
        "clear": clear_n,
        "segments": chunks,
        "confirm": "space",
        "send": mode,
    }
    if focus_wait:                 # 仅显式覆盖时才传；默认由固件按拟人节奏随机等待
        params["focus_wait"] = int(focus_wait)
    if mode == "tap":
        params["send_point"] = [sx, sy]

    if dry_run:
        print(json.dumps({"action": "SEND_MESSAGE", "params": params},
                         ensure_ascii=False, indent=2))
        return True

    # 估算超时：TAP ~1.6s，清空/输入/动作间隔按最慢节奏放宽
    total = sum(len(c) for c in chunks)
    timeout = (3.0 + clear_n * 0.08 + total * 0.10
               + len(chunks) * 1.4 + 2.0)
    t0 = time.time()
    ok = dev.command("SEND_MESSAGE", params, wait_timeout=timeout)
    print(f"sent={ok} mode={mode} chunks={len(chunks)} clear={clear_n} "
          f"chars={total} elapsed={time.time()-t0:.2f}s")
    if not ok:
        print("  segments:", chunks)
    return ok


def main():
    ap = argparse.ArgumentParser(description="One-shot type & send a message through BLE HID")
    ap.add_argument("text", nargs="?", help="要发送的文本（中文自动转拼音）；用 - 从 stdin 读取")
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--port", help="覆盖 config.json 的串口号")
    ap.add_argument("--baud", type=int, help="覆盖 config.json 的波特率")
    ap.add_argument("--clear", type=int, default=None, metavar="N",
                    help="发送前先按 N 次退格清空输入框（默认用 config clear_backspaces=20）")
    ap.add_argument("--focus-wait", type=int, default=None, help="点击输入框后等待毫秒（默认由固件按 300-500ms 随机）")
    ap.add_argument("--dry-run", action="store_true", help="只打印 SEND_MESSAGE 参数，不动设备")
    ap.add_argument("--max-chars", type=int, default=10, help="每段最多汉字数（默认 10）")
    ap.add_argument("--send-mode", choices=["enter", "tap"], help="覆盖 config.json 的 send_mode")
    ap.add_argument("--json", action="store_true", help="输出 JSON 结果行，便于调用方解析")
    args = ap.parse_args()

    text = args.text
    if text in (None, "-"):
        text = sys.stdin.read()
    text = (text or "").strip()
    if not text:
        sys.exit("no text given")

    root = Path(__file__).resolve().parent
    cfg = json.loads((root / args.config).read_text(encoding="utf-8"))

    if args.dry_run:
        ok = send_message(None, text, cfg, dry_run=True, max_chars=args.max_chars,
                          send_mode=args.send_mode, clear=args.clear,
                          focus_wait=args.focus_wait)
        sys.exit(0 if ok else 1)

    dev = Device(args.port or cfg.get("port", "COM10"), args.baud or cfg.get("baud", 115200))
    try:
        ok = send_message(dev, text, cfg, clear=args.clear,
                          max_chars=args.max_chars, send_mode=args.send_mode,
                          focus_wait=args.focus_wait)
    finally:
        dev.close()
    if args.json:
        print(json.dumps({"ok": ok, "text": text}, ensure_ascii=False))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
