# 微信输入并发送（SKILL）

> 手机 1080×2412，百度输入法中文拼音；发送只用 BLE HID，ADB 只截图不操作。
> **微信已无发送按钮。** 开启「回车键发送消息」后界面不显示发送按钮，发送只按 `ENTER`。

## 怎么做

```bash
cd BlueHIDFlow/host
.venv/Scripts/python.exe send_text.py "人生|rensheng 就像|jiuxiang 一场|yichang 旅行|lvxing"
```

读聊天（只读截图 + OCR，写 `chat_log.jsonl`）：
```bash
.venv/Scripts/python.exe wechat_read.py            # 读取并记录
.venv/Scripts/python.exe wechat_read.py --no-save  # 只看不记
```

## 给「词|拼音」的规则

- 大模型直接输出 `词|拼音`，空格或换行分隔；拼音全小写，ü 写 v。
- 一个词一条，词要常用：输入法每词只按空格选**首候选**。
  会选错的例子：`逐词|zhuci→主次`、`固化|guhua→固话`、`整句|zhengju→证据`、`九|jiu→就`。
  对策：换常用说法 / 拆成单字词（`的|de 是|shi`）/ 发完 `wechat_read.py` 核对。
- 不要整句拼音连写；不要用单引号 `'`（不是分词符，会留下 `‘`）；不要发标点。
- 纯英文/数字可直接发（不带 `|` 时走 pypinyin 兼容模式）。

## 固件一条 SEND_MESSAGE 做什么

1. `TAP(486,2280)` 聚焦输入框（键盘弹出/收起都安全）
2. `BACKSPACE × 20` 清空（`config.json: clear_backspaces`）
3. 逐词：输入拼音 → 等 140–240ms → `SPACE` 选首选 → 词间 80–160ms
4. `ENTER` 回车发送

## 固定值

| 项 | 值 |
|---|---|
| 输入框聚焦点 | (486, 2280) |
| 发送 | `ENTER`（微信：我 → 设置 → 聊天 → 回车键发送消息 开启） |
| 键盘状态 | 百度输入法，中文拼音（英文模式会发拼音原文） |
| 串口 / ADB | COM10 115200 / `2f6046ec` |

## 时序（固件随机）

| 动作 | 范围 |
|---|---|
| 鼠标移动包 | 35–60ms |
| 按键按住 / 键间 | 15–30ms / 25–60ms |
| 点击按住 | 45–90ms |
| 大步骤之间 | 300–500ms |
| 打完拼音→空格 | 140–240ms |
| 词与词之间 | 80–160ms |
| 发送后 | 0ms |

耗时：短句 8–10 字约 6.7–7.5s（清空 20）；37 字 18 词约 17.5s。

## 排查

| 现象 | 处理 |
|---|---|
| 发出拼音原文 | 手机输入法切回中文拼音 |
| 带 `‘` 或数字 | 去掉分隔符，改 `词|拼音` |
| 同音错字 | 换常用说法 / 拆单字 / 发完核对 |
| 没发出（换行） | 确认手机开启「回车键发送消息」（已无发送按钮可点） |
| 点击漂移 | `CALIBRATE {"sensitivity":1.0}`（已持久化） |
| 聊天记录混入键盘文字 | 已修：键盘弹出时 `wechat_read.py` 只读 y<1630 |

## 命令与自检

```bash
.venv/Scripts/python.exe send_text.py "你好|nihao 世界|shijie" --dry-run   # 预演
.venv/Scripts/python.exe test_pacing.py "你好|nihao 世界|shijie"            # 烧录前自检
.venv/Scripts/python.exe send_text.py "你好|nihao" --json                   # 机器可读结果
```
可选：`--clear N`、`--no-clear`、`--focus-wait MS`、`--port COM10`。

文件：`host/send_text.py` 发送、`host/wechat_read.py` 读取、`host/wechat_watch.py` 监听新消息（每 1s 截屏、哈希变化才 OCR，检测到对方新消息退出交上层回复）、`host/test_pacing.py` 自检、`host/config.json` 配置、`src/commands/cmd_wechat.cpp` 固件实现。
