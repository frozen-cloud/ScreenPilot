# ScreenPilot（屏幕领航）

**用摄像头“看”手机屏幕，用 BLE HID“动手”自动回复微信。**

ScreenPilot 是基于 [antgroup/BlueHIDFlow](https://github.com/antgroup/BlueHIDFlow) 改造的实测版本，目标硬件为 **ESP32-S3-CAM N16R8（16MB Flash + 8MB PSRAM + OV5640）**。它把原项目的 MQTT/AP 远程架构改成了 **USB 串口直连 + 本地 OCR + 本地知识库** 的闭环，插上 USB 就能运行，不需要路由器、Broker 或云端 API。

> 本项目沿用上游 Apache-2.0 许可证，详见 [LICENSE](LICENSE)。

## 和上游 BlueHIDFlow 的区别

| 项目 | 上游 BlueHIDFlow | ScreenPilot |
|------|------------------|-------------|
| 通信通道 | WiFi + MQTT + Web 配网 | USB 串口（CDC，115200） |
| HID 模式 | 键盘 / 鼠标二选一，切换要重启 | **COMBINED 键鼠合一**，一个 BLE 设备同时发键盘和鼠标报告 |
| 摄像头 | 代码被注释禁用，默认 OV2640 引脚 | 启用，适配 **OV5640** 引脚与初始化 |
| 设备名 | 广播包里没有名字，安卓看不到 | 广播写入设备名 + Scan Response，稳定显示 |
| 回复逻辑 | 无 | 上位机本地 OCR + 知识库匹配 + 拼音回复 |
| 依赖 | 两个 HijelHID git 库 | 去掉，用内置轻量实现，避免网络下载失败 |

## 工作原理

```
手机微信界面 ──摄像头(OV5640)──▶ ESP32-S3 ──USB串口(JPEG)──▶ PC 上位机
                                                                  │
                                                    OCR + 知识库匹配
                                                                  │
                          安卓手机 ◀──BLE HID(键鼠合一)── ESP32-S3 ◀──TAP/INPUT/KEY_PRESS
```

标准 BLE HID 键盘**不能直接输入中文**，因此中文回复通过“拼音输入 → 空格选字 → 点击发送按钮”实现，需要手机输入法处于**中文拼音状态**。安卓微信里 `ENTER` 默认是换行不是发送，所以发送靠键盘收起后点右下角绿色「发送」按钮（实测坐标 1080×2412 下 `(985, 2267)`），或提前在手机微信「我 → 设置 → 聊天 → 回车键发送消息」打开开关。详见 [`docs/INPUT_AND_SEND.md`](docs/INPUT_AND_SEND.md)。

## 硬件与引脚

ESP32-S3-CAM N16R8 板载 OV5640，引脚定义见 `include/gpio_config.h`：

| 信号 | GPIO | 信号 | GPIO |
|------|------|------|------|
| XCLK | 15 | D0–D7 | 11–16 |
| SIOD (SDA) | 4 | VSYNC | 6 |
| SIOC (SCL) | 5 | HREF | 7 |
| PCLK | 13 | | |

## 快速开始

### 1. 编译与烧录

```bash
cp config.example.h include/config.h
pio pkg install
pio run -j 8
pio run --target upload --upload-port COM10   # 换成你的端口
```

> `config.example.h` 里默认定义了 `BLUEHID_USB_ONLY`，会关闭 WiFi AP / Web / MQTT，把内部 RAM 留给摄像头 DMA。**用 USB 方案时不要注释掉。**

### 2. 配对手机

安卓蓝牙搜索设备（名称为芯片 MAC，例如 `D885ACCA624C`），配对连接。设备广播 HID 服务（UUID `0x1812`），配对后会自动重连。

### 3. 校准输入框坐标

把手机屏幕上的微信输入框坐标（像素）填进 `host/config.json` 的 `input_point`。可用校准工具测试点击：

```bash
cd host
.venv/Scripts/python.exe calibrate.py --tap X Y
```

### 4. 运行上位机

```bash
cd host
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
.venv/Scripts/python.exe wechat_reply.py --dry-run          # 只看识别结果，不发送
.venv/Scripts/python.exe wechat_reply.py --once --save-frames # 截图 + OCR，保存到 frames/
.venv/Scripts/python.exe wechat_reply.py                    # 正式运行，自动回复
```

回复话术在 `host/knowledge.json` 里编辑，每条包含 `keywords`、`reply_display`、`reply_pinyin`、`reply_ascii`。

## 串口协议

主机发送 JSON 行，设备返回 `ACK:` / `IMG:` / `ERR:` 行：

| 命令 | 参数 | 用途 |
|------|------|------|
| `STATUS` | — | 查询 BLE 连接、HID 模式、设备名 |
| `CAMERA_STATUS` | — | 查询摄像头初始化状态 |
| `CAPTURE` | `quality` | 抓取一帧，返回 `IMG:<base64(JPEG)>` |
| `CAM_SET` | `aec`, `aec_value`, `wb_mode`, `brightness`, `contrast`, `resolution` 等 | 实时调节传感器参数，无需重新烧录 |
| `TAP` | `x`, `y`, `duration` | 绝对坐标点击 |
| `SWIPE` | `from_x`, `from_y`, `to_x`, `to_y` | 滑动 |
| `INPUT` | `text`, `confirm` | 输入文本（可带确认键） |
| `KEY_PRESS` | `key` | 单键按下 |
| `SET_CONFIG` | `{"camera":{"resolution":4}}` | 持久化配置到 NVS |

`resolution` 取值：0=QVGA(320×240)、1=VGA、2=SVGA(800×600)、3=XGA(1024×768)、4=SXGA(1280×960)。

## 预览与调焦

```bash
.venv/Scripts/python.exe preview.py --set aec=0 aec_value=700 wb_mode=3
```

预览窗口顶部实时显示清晰度分数（拉普拉斯方差）和 `BLURRY / SOFT / GOOD` 状态。快捷键：

- `[` / `]`：调曝光
- `,` / `.`：调亮度
- `-` / `=`：调对比度
- `s`：存快照，`q`：退出

**注意**：OV5640 模组多为固定焦距，需要把手机放到合适距离（或旋拧镜头）让文字清晰，否则 OCR 无法识别。清晰度分数 > 80 时识别效果较好。

## 已知限制

- BLE HID 不支持直接输入中文，依赖手机拼音输入法；不同输入法的候选词顺序可能不同。
- 部分安卓系统对 BLE HID 的配对和自动重连策略不同，可能需要重新配对。
- 摄像头需要物理对焦；画面过暗或过曝都会显著降低 OCR 准确率。
- 本项目仅用于个人自动化与无障碍辅助，请遵守当地法律和平台服务条款。

## 致谢

基于 [antgroup/BlueHIDFlow](https://github.com/antgroup/BlueHIDFlow) 改造，保留原项目 Apache-2.0 许可证。
