#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""烧录前本地自检：静态检查固件里的随机延时范围 + 蒙特卡洛估算总耗时。

用法：
    python test_pacing.py                       # 用默认示例句自检
    python test_pacing.py "床前明月光，疑是地上霜。" --clear 20

做两件事：
  1. 解析 src/commands/cmd_wechat.cpp 和 src/ble_hid_combined.cpp 里的
     *_RandRange(lo, hi) / randRange(lo, hi)，断言没有超出上限的等待
     （防止 600-900ms 这类离群值、或发送后 500-900ms 干等再次混进来）。
  2. 用解析到的区间做 5000 次模拟，给出各阶段平均/最慢耗时与总耗时，
     烧录前就能预判一条消息要多久。
"""
from __future__ import annotations

import argparse
import re
import random
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WECHAT_CPP = ROOT / "src" / "commands" / "cmd_wechat.cpp"
HID_CPP = ROOT / "src" / "ble_hid_combined.cpp"

# (上限 ms, 说明)：动作间隔最多 500，键鼠微动作最多 90
LIMITS = {
    "wechat": (500, "cmd_wechat.cpp 动作/阶段间隔"),
    "hid": (90, "ble_hid_combined.cpp 键鼠微动作"),
}


def parse_ranges(path: Path, fn: str) -> list[tuple[int, int, int]]:
    """返回 [(lo, hi, 行号)]，匹配 fn(lo, hi)。"""
    pat = re.compile(rf"\b{fn}\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)")
    out = []
    for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        for m in pat.finditer(line):
            out.append((int(m.group(1)), int(m.group(2)), no))
    return out


def static_checks() -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    errors: list[str] = []
    wx = [r for r in parse_ranges(WECHAT_CPP, "wxRandRange")]
    hid = [r for r in parse_ranges(HID_CPP, "randRange")]
    if not wx:
        errors.append("没有解析到 wxRandRange(...) —— 检查正则或源码改动")
    if not hid:
        errors.append("没有解析到 randRange(...) —— 检查正则或源码改动")

    for name, ranges in (("wechat", wx), ("hid", hid)):
        limit, desc = LIMITS[name]
        for lo, hi, no in ranges:
            if lo > hi:
                errors.append(f"{desc}: 第 {no} 行区间反了 ({lo},{hi})")
            if hi > limit:
                errors.append(f"{desc}: 第 {no} 行 ({lo},{hi}) 超过上限 {limit}ms")
            if lo < 0:
                errors.append(f"{desc}: 第 {no} 行出现负延时")

    # 明确禁止的关键点：发送后不再干等，10% 概率长停顿不再存在
    src = WECHAT_CPP.read_text(encoding="utf-8")
    if re.search(r"delay\(\s*wxRandRange\(\s*500\s*,\s*900\s*\)", src):
        errors.append("cmd_wechat.cpp 仍存在发送后 delay(wxRandRange(500,900))")
    if re.search(r"wxActionGap\(\)\s*\{[^}]*%", src, re.S):
        errors.append("wxActionGap 里还有概率分支（应为固定 300-500ms 均匀随机）")
    if re.search(r"delay\(\s*(?:[5-9]\d{2}|\d{4,})\s*\)\s*;", src):
        errors.append("cmd_wechat.cpp 存在 >=500ms 的固定 delay(...)")

    if errors:
        for e in errors:
            print("  [FAIL]", e)
        sys.exit(1)
    print(f"  静态检查通过: wechat {len(wx)} 处区间, hid {len(hid)} 处区间, 全部在限制内")
    return [(lo, hi) for lo, hi, _ in wx], [(lo, hi) for lo, hi, _ in hid]


def simulate(text: str, clear: int, screen: tuple[int, int],
             wx: list[tuple[int, int]], hid: list[tuple[int, int]],
             trials: int = 5000) -> dict:
    """按固件真实逻辑复算耗时。间隔取自源码解析结果。

    text 含 '|' 时按“大模型分词模式”（fast_words=true，词间 120-260ms）模拟；
    否则按旧的整段输入模式模拟。
    """
    from send_text import parse_word_spec, plan_chunks

    words_mode = "|" in text
    if words_mode:
        chunks = [py for _, py in parse_word_spec(text)]
    else:
        chunks = plan_chunks(text)
    w, h = screen
    sens = 1.0
    home_steps = int(max(w, h) / (127.0 * sens)) + 5
    # TAP 落点 (486,2280)：纵向距离 2280/1.0，每包最多 127 单位
    move_steps = (int(2280 / sens) + 126) // 127

    def u(rng: random.Random, lo: int, hi: int) -> float:
        return rng.uniform(lo, hi)

    # 从源码解析结果推断语义区间（按数值形状识别）
    def pick(lo: int, hi: int) -> tuple[int, int]:
        for r in wx + hid:
            if r == (lo, hi):
                return r
        raise AssertionError(f"源码中未找到区间 ({lo},{hi})")

    key_hold = pick(15, 30)
    key_gap = pick(25, 60)
    pkt = pick(35, 60)
    settle = pick(40, 90)
    click = pick(45, 90)
    gap = pick(300, 500)
    confirm_wait = pick(200, 350)
    pick(320, 420)   # tap 模式收键盘等待：仅校验存在且在限制内
    word_gap = pick(80, 160)      # fast_words 词间打字节奏
    fast_confirm = pick(140, 240) # fast_words 打字完到按空格的等待

    key_cost = statistics.mean(key_hold) + statistics.mean(key_gap)
    totals, parts = [], {"focus": [], "clear": [], "type": [], "send": []}
    for _ in range(trials):
        rng = random.Random()
        focus = (home_steps * u(rng, *pkt) + u(rng, *settle)
                 + move_steps * u(rng, *pkt) + u(rng, *click) + u(rng, *gap))
        clr = clear * key_cost + u(rng, *gap) if clear > 0 else 0.0
        typ = 0.0
        for c in chunks:
            typ += len(c) * key_cost
            typ += u(rng, *(fast_confirm if words_mode else confirm_wait)) + key_cost
            typ += u(rng, *word_gap) if words_mode else u(rng, *gap)
        snd = u(rng, *gap) + key_cost     # 打完字 -> 回车；发送后 0ms
        parts["focus"].append(focus)
        parts["clear"].append(clr)
        parts["type"].append(typ)
        parts["send"].append(snd)
        totals.append(focus + clr + typ + snd)

    totals.sort()
    res = {
        "chunks": chunks,
        "chars": sum(len(c) for c in chunks),
        "home_steps": home_steps,
        "move_steps": move_steps,
        "mean": statistics.mean(totals),
        "p50": totals[len(totals) // 2],
        "p95": totals[int(len(totals) * 0.95)],
        "max": totals[-1],
        "parts": {k: statistics.mean(v) for k, v in parts.items()},
    }
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("text", nargs="?", default="床前明月光，疑是地上霜。")
    ap.add_argument("--clear", type=int, default=20)
    ap.add_argument("--trials", type=int, default=5000)
    args = ap.parse_args()

    print("== 1) 静态检查固件延时区间 ==")
    wx, hid = static_checks()

    print("== 2) 估算总耗时（%d 次模拟）==" % args.trials)
    r = simulate(args.text, args.clear, (1080, 2412), wx, hid, args.trials)
    print(f"  文本: {args.text}  ({r['chars']} 字母, {len(r['chunks'])} 段)")
    print(f"  分段: {r['chunks']}")
    print(f"  TAP: 归零 {r['home_steps']} 步 + 移动 {r['move_steps']} 步")
    p = r["parts"]
    print(f"  阶段均值: 聚焦 {p['focus']/1000:.2f}s | 清空x{args.clear} {p['clear']/1000:.2f}s | "
          f"输入 {p['type']/1000:.2f}s | 发送 {p['send']/1000:.2f}s")
    print(f"  总耗时: 平均 {r['mean']/1000:.2f}s | P50 {r['p50']/1000:.2f}s | "
          f"P95 {r['p95']/1000:.2f}s | 最慢 {r['max']/1000:.2f}s")
    print("  结论: 发送后无额外等待，动作间隔 300-500ms，无 500ms 以上离群停顿")


if __name__ == "__main__":
    main()
