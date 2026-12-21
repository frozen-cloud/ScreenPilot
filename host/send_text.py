#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一条命令完成：点输入框 → 清空 → 中文转拼音输入选字 → 发送。

对上层（人或大模型）只有一条指令：

    python send_text.py "床前明月光，疑是地上霜。"

脚本内部固化全部 BLE HID 操作：
  1. TAP input_point          聚焦微信输入框
  2. KEY_PRESS BACKSPACE x N  清空残留文字（默认 24 次，可 --no-clear 跳过）
  3. INPUT text + confirm=space  每个分句/分段发一串拼音，固件 500ms 后按空格选第一个候选
  4. 发送：send_mode=enter → KEY_PRESS ENTER（手机已开“回车键发送消息”）
           send_mode=tap   → KEY_PRESS BACK 收键盘 → TAP send_point

注意/约束：
  - 手机微信必须停在聊天页，输入法必须是“中文拼音”状态。
  - 纯英文/数字文本直接按键盘输入，不转拼音。
  - 中文标点会被去掉（微信候选栏不支持直接出标点）。
  - 选字只按第一个候选：多音字/生僻词可能出错，长句默认按标点分句、每段最多 max_chars 个汉字。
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
# 中英文标点/空白都当作分句符
SPLIT_RE = re.compile(r"[\s,，。.、!！?？;；:：\"'“”‘’（）()《》<>—\-~·…]+")


def _is_cjk(ch: str) -> bool:
    return bool(CJK_RE.match(ch))


def plan_chunks(text: str, max_chars: int = 10) -> list[str]:
    """把一段文本变成要依次 INPUT 的字符串列表。

    中文：按标点分句，再按每段最多 max_chars 个汉字切开，转成无空格拼音。
    纯 ASCII：原样保留（整段直接键入）。
    """
    text = text.strip()
    if not text:
        return []
    if not CJK_RE.search(text):
        # 英文/数字：不转拼音，整段输入
        return [text]

    chunks: list[str] = []
    for clause in SPLIT_RE.split(text):
        if not clause:
            continue
        if not CJK_RE.search(clause):
            # 夹在中文里的数字/英文片段，直接输入
            if clause.strip():
                chunks.append(clause.strip())
            continue
        if lazy_pinyin is None:
            raise RuntimeError("缺少 pypinyin：请先 pip install pypinyin")
        # 按汉字个数分段，避免整句过长导致输入法分词/选字跑偏
        buf: list[str] = []
        for ch in clause:
            buf.append(ch)
            if len(buf) >= max_chars:
                chunks.append("".join(lazy_pinyin("".join(buf))))
                buf = []
        if buf:
            chunks.append("".join(lazy_pinyin("".join(buf))))
    return chunks


def send_message(dev: Device, text: str, cfg: dict, *,
                 clear: int = 0, dry_run: bool = False,
                 max_chars: int = 10, send_mode: str | None = None) -> bool:
    """完整 HID 流程：聚焦 → (可选)清空 → 输入 → 发送。返回是否全部命令成功。"""
    chunks = plan_chunks(text, max_chars)
    if not chunks:
        print("empty text, nothing to send")
        return False

    mode = send_mode or cfg.get("send_mode", "enter")
    ok = True
    t0 = time.time()

    if dry_run:
        print("[dry-run] chunks to type:")
        for c in chunks:
            print("  INPUT", repr(c), "+ space")
        print("[dry-run] send_mode =", mode)
        return True

    # 1) 聚焦输入框（任何情况下都先点输入框，不能省）
    ix, iy = cfg.get("input_point", [450, 2267])
    print(f"[1/4] focus input: TAP ({ix},{iy})")
    if not dev.command("TAP", {"x": ix, "y": iy}):
        print("tap input_point failed")
        return False
    time.sleep(1.2)  # 等输入法键盘弹出/输入框获得光标

    # 2) 清空残留（默认跳过：每次成功发送后微信会清空输入框；一条退格约 0.5s，非必要不按）
    if clear and int(clear) > 0:
        print(f"[2/4] clear: BACKSPACE x{int(clear)}")
        for _ in range(int(clear)):
            dev.command("KEY_PRESS", {"key": "BACKSPACE"})
            time.sleep(0.02)
        time.sleep(0.2)
    else:
        print("[2/4] clear: skip")

    # 3) 逐段输入 + 空格选字
    print(f"[3/4] type: {len(chunks)} chunk(s) via INPUT+space")
    for c in chunks:
        if not dev.command("INPUT", {"text": c, "confirm": "space"}):
            print("INPUT failed:", c)
            ok = False
            break
        time.sleep(0.35)

    # 4) 发送
    if ok:
        print(f"[4/4] send: mode={mode}")
        if mode == "enter":
            ok = dev.command("KEY_PRESS", {"key": "ENTER"})
        else:
            dev.command("KEY_PRESS", {"key": "BACK"})
            time.sleep(0.9)
            sx, sy = cfg.get("send_point", [985, 2267])
            ok = dev.command("TAP", {"x": sx, "y": sy})
            time.sleep(0.5)

    print(f"sent={ok} mode={mode} chunks={len(chunks)} elapsed={time.time()-t0:.2f}s")
    return ok


def main():
    ap = argparse.ArgumentParser(description="One-shot type & send a message through BLE HID")
    ap.add_argument("text", nargs="?", help="要发送的文本（中文自动转拼音）；用 - 从 stdin 读取")
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--port", help="覆盖 config.json 的串口号")
    ap.add_argument("--baud", type=int, help="覆盖 config.json 的波特率")
    ap.add_argument("--clear", type=int, default=0, metavar="N",
                    help="发送前先连按 N 次退格清空输入框（默认 0；残留较多时用 24）")
    ap.add_argument("--dry-run", action="store_true", help="只打印拼音计划，不动设备")
    ap.add_argument("--max-chars", type=int, default=10, help="每段最多汉字数（默认 10）")
    ap.add_argument("--send-mode", choices=["enter", "tap"], help="覆盖 config.json 的 send_mode")
    ap.add_argument("--keep-ascii", action="store_true", help="纯英文/数字时原样输入（默认行为）")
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
        send_message(None, text, cfg, dry_run=True, max_chars=args.max_chars,
                     send_mode=args.send_mode)
        return

    port = args.port or cfg.get("port", "COM10")
    baud = args.baud or cfg.get("baud", 115200)
    dev = Device(port, baud)
    try:
        ok = send_message(dev, text, cfg, clear=args.clear,
                          max_chars=args.max_chars, send_mode=args.send_mode)
    finally:
        dev.close()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
