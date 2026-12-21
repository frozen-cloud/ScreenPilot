# 微信输入并发送 —— 固化操作手册（SKILL）

> 更新：2026-12-21 23:52
> 适用：ScreenPilot（ESP32-S3-CAM + BLE HID COMBINED），手机 1080×2412（OPPO + 百度输入法定制版 + 9 键拼音）
> 原则：发送只用 **BLE HID**；ADB **只用于截图读取聊天内容**，禁止点击/输入/按键。

## 0. 一条命令（日常直接用这个）

```bash
cd BlueHIDFlow/host
.venv/Scripts/python.exe send_text.py "人生|rensheng 就像|jiuxiang 一场|yichang 旅行|lvxing"
```

**由大模型直接输出 `词|拼音`**（空格或换行分隔，拼音全小写、ü 写 v），脚本不调用 pypinyin/jieba。

固件在一条 `SEND_MESSAGE` 内完成全部动作（一次串口往返）：
1. `TAP(486,2280)` 聚焦输入框（键盘弹出/收起两种状态都安全）
2. `BACKSPACE × 20` 清空残留（`config.json: clear_backspaces`）
3. 逐词：输入该词拼音 → 等 140–240ms → `SPACE` 选首选字 → 词间 80–160ms
4. `ENTER` 回车发送（微信已开启「回车键发送消息」）

读聊天内容（只读截图 + OCR，写 `chat_log.jsonl`）：
```bash
.venv/Scripts/python.exe wechat_read.py            # 读取并记录
.venv/Scripts/python.exe wechat_read.py --no-save  # 只看不记
```

## 1. 大模型怎么给「词|拼音」

- 一个词一个 `词|拼音`，如 `晚上|wanshang 十一点|shiyidian 二十九|ershijiu 分|fen 啦|la`。
- **词要选常用词**：输入法对每个词只按空格选**首候选**。冷门词/同音词会被选成高频词：
  - 实测错例：`逐词|zhuci → 主次`、`固化|guhua → 固话`、`整句|zhengju → 证据`、`连写|lianxie → 练写`、`九|jiu → 就`。
  - 对策：① 换成更常用的说法（“已固化”→“固定好了”）；② 拆成单字词让每个字单独选首选（`的是` → `的|de 是|shi`）；③ 拿不准就先发短句、发完 `wechat_read.py` 核对。
- 整句拼音**不要连写**：30 个字母连写会被输入法自行切词按词频选字，错字率高。
- **不要用单引号 `'` 当分隔符**（见第 2 节）。
- 标点无法输入（会被丢掉），聊天用短句、无标点即可。
- 纯英文/数字消息可走兼容模式直接按键（不带 `|` 时脚本用 pypinyin，需已装 pypinyin）。

实测全对的长段（37 字、18 词）：
```
人生|rensheng 就像|jiuxiang 一场|yichang 旅行|lvxing 不必|bubi 在乎|zaihu 目的地|mudidi 在乎|zaihu 的|de 是|shi 沿途|yantu 的|de 风景|fengjing 以及|yiji 看|kan 风景|fengjing 的|de 心情|xinqing
→ 人生就像一场旅行不必在乎目的地在乎的是沿途的风景以及看风景的心情
```

## 2. 关键结论：单引号/分词键为什么不行（已查官方文档 + 实测）

- 百度输入法官方（Android 版说明）：9 键的**分词**是软键盘上的【分词】键（数字 1 键位置），26 键用 Z 上滑；
  **硬件键盘**只有“空格选首选、回车输入码上屏、Shift+空格切中英文”，**没有把单引号映射为分词符**。
- 只有百度“在线网页版拼音输入法”支持用引号键作为音节分隔符（`xi'an → 西安`），手机端不适用。
- HID 实测：
  - 发 `'` → 直接当普通标点提交，消息里留下 `‘`（如 `人生‘就像‘一场…`）；
  - 发 `1` → 变成拼音里的字符 `1`（候选“洗1安”）；
  - `wan'shang` 会把 `wan` 直接提交成首选“玩” → “玩上”。
- 正确替代：**一词一输入 + 空格**。词边界由大模型给出，不依赖任何分隔符，不产生多余字符。

## 3. 手机侧固定事实（1080×2412）

| 项目 | 值 |
|---|---|
| 输入框聚焦点 | **(486, 2280)**（键盘收起/弹出都安全；弹出时最多落到空格，多一个空格会被清空步骤删掉） |
| 发送按钮中心 | **(985, 2267)**（键盘收起时；默认用 ENTER，不用点它） |
| 发送方式 | `ENTER`（需微信：我 → 设置 → 聊天 → 回车键发送消息 开启） |
| 输入法 | 百度输入法定制版，**中文拼音**状态（当前是 9 键；英文模式会输出拼音原文） |
| 设备 | ESP32-S3 原生 USB 串口 COM10 115200；ADB serial `2f6046ec` |

## 4. 时序参数（固件内随机，无固定节奏）

| 动作 | 范围 |
|---|---|
| 鼠标移动包间隔 | 35–60ms（低于 35ms 会被 BLE 合并丢步） |
| 按键按住 / 键间 | 15–30ms / 25–60ms |
| 鼠标点击按住 | 45–90ms |
| 大步骤之间（聚焦后、清空后、输入完到发送） | 300–500ms |
| 逐词模式：打完拼音→空格 | 140–240ms |
| 逐词模式：词与词之间 | 80–160ms |
| 发送后 | 0ms（不再等 500–900ms） |

耗时参考（烧录前用 `test_pacing.py` 估算，误差 <5%）：
- 短句 8–10 字（清空 20）：约 6.7–7.5s，其中 TAP 约 2.5s、清空 1.7s、输入 1.6–2.5s、发送 0.46s。
- 长段 37 字 18 词：约 17.5s（预测 17.44s）。

## 5. 常见问题排查

| 现象 | 原因 | 处理 |
|---|---|---|
| 发出来是拼音原文（如 `shixuyouhuace…`） | 输入法在英文模式 | 手机点「中/英」切回中文拼音（或在输入框长按空格切输入法） |
| 消息里带 `‘` 或数字 | 用了单引号/数字 1 作分隔 | 不要用分隔符，改 `词|拼音` 逐词输入 |
| 同音字错（九→就、逐词→主次） | 输入法只选词的首候选 | 换常用说法 / 拆单字 / 发完用 `wechat_read.py` 核对 |
| 聊天记录里出现键盘按键文字（`88 3 2分词DEF`） | 键盘弹出时旧版 OCR 把键盘当消息 | 已修：`wechat_read.py` 检测到键盘时只读 y<1630 的聊天区 |
| 文字没发出 | ENTER 变换行 | 确认开启了「回车键发送消息」，或用 `--send-mode tap` |
| 聚焦/点击漂移 | 鼠标灵敏度不是 1.0 | `CALIBRATE {"sensitivity":1.0}`（会写入 Preferences，重启仍生效） |

## 6. 命令参数与烧录前自检

```bash
# 参数预演（不动设备）
.venv/Scripts/python.exe send_text.py "你好|nihao 世界|shijie" --dry-run
# 烧录前时序/区间自检（静态检查 + 5000 次模拟）
.venv/Scripts/python.exe test_pacing.py "你好|nihao 世界|shijie"
# 发送并输出机器可读结果
.venv/Scripts/python.exe send_text.py "你好|nihao" --json
```
可选：`--clear N`（默认 20）、`--no-clear`、`--send-mode enter|tap`、`--focus-wait MS`、`--port COM10`。

固件 `SEND_MESSAGE` 参数：`focus`、`focus_wait`、`clear`、`segments`（拼音词列表）、`confirm`（space/enter/none）、`seg_wait`、`send`（enter/tap/none）、`send_point`、`fast_words`（逐词模式）。

已知限制：候选栏校验（截图选数字键）尚未实现；首候选同音词靠大模型选词规避。若后续要做高准确率任意文本，可在每词后截图 OCR 候选栏再决定按空格还是数字键。

## 7. 文件索引

- `host/send_text.py` —— 一条命令发送（`词|拼音` 推荐，纯文本兼容）
- `host/wechat_read.py` —— ADB 截图 + RapidOCR 解析聊天（me/other、过滤键盘）
- `host/test_pacing.py` —— 烧录前延时区间静态检查 + 耗时模拟
- `host/config.json` —— 坐标/串口/清空次数/ADB 路径
- `src/commands/cmd_wechat.cpp` —— 固件 `SEND_MESSAGE` 实现与节奏
- `host/wechat_reply.py` —— 旧版自动回复（相机 OCR + 知识库），发送走 HID
