#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一条命令完成微信输入+发送（纯 BLE HID，不看屏幕、不用 ADB）。

推荐用法（大模型直接输出“词|拼音”，不调用 pypinyin/jieba）：

    python send_text.py "人生|rensheng 就像|jiuxiang 一场|yichang 旅行|lvxing"

流程全部在固件一条 SEND_MESSAGE 内完成（一次串口往返）：
  1. TAP 输入框聚焦（(486,2280)，键盘弹出/收起两种状态都安全）
  2. BACKSPACE x N 清空残留（clear_backspaces，默认 20）
  3. 逐词 INPUT 拼音 + SPACE 选首选字（打完等 140-240ms 按空格，词间 80-160ms）
  4. ENTER 回车发送（需微信开启“回车键发送消息”）

为什么用“词|拼音”：
  - Android 百度输入法的单引号不是分词符，HID 发 ' 会变成字面标点 ‘ 留在消息里；
    数字 1 也会变成拼音里的字符。分词键只在软键盘上，硬件键盘触发不了。
  - 逐词输入 + 空格提交首选字，无需任何分隔符，实测长段 37 字零错字。
  - 大模型负责分词和给拼音；遇到句中易选错的词可拆成单字词，如 的是 -> de shi。

兼容用法（纯文本，自动按标点分句 + pypinyin，需要 pypinyin）：
    python send_text.py "床前明月光，疑是地上霜。"

约束：
  - 微信停在聊天页，输入法处于中文拼音状态（不是英文模式）。
  - 拼音只允许小写字母(a-z)，ü 写作 v（如 lvxing）；不要带引号/空格。
  - 标点不会输入；纯英文/数字走兼容模式直接按键输入。

拟人节奏（固件随机）：鼠标包 35-60ms、键按住 15-30ms、键间 25-60ms、
点击 45-90ms、大步骤之间 300-500ms、发送后立即返回。
ADB 仅用于 wechat_read.py 截图读取聊天内容，不参与发送。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

from wechat_reply import Device

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
SPLIT_RE = re.compile(r"[\s,，。.、!！?？;；:：\"'“”‘’（）()《》<>—\-~·…]+")


def parse_word_spec(spec: str) -> list[tuple[str, str]]:
    """解析大模型输出的 “词|拼音” 序列，返回 [(词, 拼音)]。

    例：'人生|rensheng 就像|jiuxiang' -> [('人生','rensheng'), ('就像','jiuxiang')]
    拼音只允许小写字母（ü 写作 v，如 lvxing），不允许 ' 等分隔符。
    """
    pairs: list[tuple[str, str]] = []
    for tok in spec.split():
        if "|" not in tok:
            raise ValueError(f"词条缺少 '|': {tok!r}（应形如 人生|rensheng）")
        word, py = tok.split("|", 1)
        py = py.strip().lower()
        if not word:
            raise ValueError(f"缺少词语: {tok!r}")
        if not py or not re.fullmatch(r"[a-z]+", py):
            raise ValueError(f"拼音只能是小写字母(a-z): {tok!r}")
        pairs.append((word, py))
    if not pairs:
        raise ValueError("没有词条")
    return pairs


def plan_chunks(text: str, max_chars: int = 10) -> list[str]:
    """兼容模式：纯文本按标点分句转无空格拼音（需要 pypinyin）。"""
    from pypinyin import lazy_pinyin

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
    """一条 SEND_MESSAGE。返回是否成功。

    text 含 '|' -> 大模型分词模式（词|拼音 空格/换行分隔），推荐；
    否则 -> 纯文本兼容模式（pypinyin 分句）。
    """
    words: list[tuple[str, str]] | None = None
    if "|" in text:
        try:
            words = parse_word_spec(text)
        except ValueError as exc:
            print(f"invalid word spec: {exc}")
            return False
        chunks = [py for _, py in words]
    else:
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
    if words is not None:
        params["fast_words"] = True
    if focus_wait:                 # 仅显式覆盖时才传；默认由固件按拟人节奏随机等待
        params["focus_wait"] = int(focus_wait)
    if mode == "tap":
        params["send_point"] = [sx, sy]

    if dry_run:
        if words:
            print("# 分词: " + " ".join(f"{w}={py}" for w, py in words))
        print(json.dumps({"action": "SEND_MESSAGE", "params": params},
                         ensure_ascii=False))
        return True

    total = sum(len(c) for c in chunks)
    if words:
        # 每词：拼音键 + 200-350ms 等确认 + 空格 + 120-260ms 词间
        timeout = 3.0 + clear_n * 0.08 + total * 0.10 + len(chunks) * 0.75 + 2.5
    else:
        timeout = 3.0 + clear_n * 0.08 + total * 0.10 + len(chunks) * 1.4 + 2.0
    t0 = time.time()
    ok = dev.command("SEND_MESSAGE", params, wait_timeout=timeout)
    unit = f"words={len(chunks)}" if words else f"chunks={len(chunks)}"
    print(f"sent={ok} mode={mode} {unit} clear={clear_n} "
          f"chars={total} elapsed={time.time()-t0:.2f}s")
    if not ok:
        print("  segments:", chunks)
    return ok


def main():
    ap = argparse.ArgumentParser(
        description="One-shot type & send via BLE HID. "
                    "Preferred input: '词|拼音 词|拼音 ...' (LLM-segmented, no pinyin lib).")
    ap.add_argument("text", nargs="?",
                    help="'词|拼音' 词条（空格/换行分隔）；纯文本则走 pypinyin 兼容模式；- 读 stdin")
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--port", help="覆盖 config.json 的串口号")
    ap.add_argument("--baud", type=int, help="覆盖 config.json 的波特率")
    ap.add_argument("--clear", type=int, default=None, metavar="N",
                    help="发送前先按 N 次退格清空输入框（默认用 config clear_backspaces=20）")
    ap.add_argument("--focus-wait", type=int, default=None,
                    help="点击输入框后等待毫秒（默认由固件按 300-500ms 随机）")
    ap.add_argument("--dry-run", action="store_true", help="只打印 SEND_MESSAGE 参数，不动设备")
    ap.add_argument("--max-chars", type=int, default=10,
                    help="纯文本兼容模式每段最多汉字数（默认 10）")
    ap.add_argument("--send-mode", choices=["enter", "tap"], help="覆盖 config.json 的 send_mode")
    ap.add_argument("--no-clear", action="store_true", help="发送前不清空输入框（--clear 0）")
    ap.add_argument("--json", action="store_true", help="输出 JSON 结果行，便于调用方解析")
    args = ap.parse_args()

    text = args.text
    if text in (None, "-"):
        text = sys.stdin.read()
    text = (text or "").strip()
    if not text:
        sys.exit("no text given")
    if args.no_clear:
        args.clear = 0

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
