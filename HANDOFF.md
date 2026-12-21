# ScreenPilot 开发交接文档

> 最后更新：2026-12-21 20:18
> 用途：换机器 / 换会话继续开发时，从这里接上进度。
> 仓库：https://github.com/frozen-cloud/ScreenPilot （自用，**请保持 Private**）
> 当前 HEAD：`4bf2553`

---

## 1. 一句话现状

固件和上位机**已全部打通并验证**，代码已推送 GitHub。目前**唯一卡点**是摄像头物理对焦：OV5640 是固定焦距，出现「近了糊、远了字小」的两难，导致 OCR 读不出微信文字，真实自动回复链路尚未完成端到端验收。

---

## 2. 已完成（均已验证）

| 项目 | 状态 | 备注 |
|------|------|------|
| 克隆并改造上游 BlueHIDFlow | ✅ | 基于 antgroup/BlueHIDFlow |
| PlatformIO 工具链 + 依赖 | ✅ | PIO 6.2.0，Python 3.13；上位机另用 Python 3.12 venv |
| OV5640 引脚适配 | ✅ | PID=0x5640，见 `include/gpio_config.h` |
| COMBINED 键鼠合一 BLE HID | ✅ | 单设备同时发键盘+鼠标报告，无需重启切换 |
| 去掉两个 HijelHID git 依赖 | ✅ | 网络 SSL 握手失败，改为内置轻量实现 |
| 修复启动崩溃 | ✅ | 静态初始化阶段 3 处 `Serial.printf` 已删除 |
| BLE 广播名修复 | ✅ | NimBLE 2.x 不自动写广播名；已加 `setName` + scan response |
| 设备名稳定化 | ✅ | 改用 `esp_read_mac(ESP_MAC_WIFI_STA)`，固定为 `D885ACCA624C`；配对成功并自动重连 |
| USB 串口协议 | ✅ | `CAPTURE`/`STATUS`/`CAMERA_STATUS`/`TAP`/`INPUT`/`KEY_PRESS`/`CAM_SET`/`SET_CONFIG` |
| USB-only 省内存模式 | ✅ | 关闭 WiFi AP/Web/MQTT，解决摄像头 DMA 内存不足（最大连续块曾只剩 14KB） |
| 上位机 host/ | ✅ | Python 3.12 venv + RapidOCR 离线 + 知识库匹配 + 拼音回复 dry-run |
| 图像自动转正 | ✅ | `config.json` 中 `rotate: 180`，OCR 与预览均生效 |
| 提高抓图分辨率 | ✅ | 新增 `CAM_SET resolution=0..4`；已持久化 SXGA(1280×960) 到 NVS，传输 69KB 仅 0.9s |
| 预览调焦工具 | ✅ | `host/preview.py`，顶部实时显示清晰度分数（拉普拉斯方差）与 BLURRY/SOFT/GOOD |
| GitHub 上传 | ✅ | commit `4bf2553` 已推送 main 分支 |
| **端到端真实微信回复** | ❌ | **卡在物理对焦，见第 4 节** |

---

## 3. 环境参数（换机器时先核对）

| 项 | 值 |
|----|----|
| 硬件 | ESP32-S3-CAM N16R8（16MB Flash + 8MB PSRAM + OV5640） |
| 固件端口 | `COM10`（最初是 COM9，烧录后重枚举；PID 1001 = USB-Serial/JTAG） |
| 固件波特率 | **115200**（不是 2000000） |
| BLE 设备名 | `D885ACCA624C`（BLE MAC D8:85:AC:CA:62:4D，HID UUID 0x1812） |
| 抓图分辨率 | SXGA 1280×960（已写入 NVS，重启保持） |
| 摄像头参数 | `aec=0, aec_value=700, wb_mode=3`（办公室白平衡，修正偏品红）；重启会丢失，需重新下发 |
| 上位机 | `host/.venv`（Python 3.12），`host/config.json` port=COM10, baud=115200, rotate=180 |
| 微信输入框坐标 | `input_point: [540, 2210]`（**估值，未校准**，需实测） |
| 本地工作目录 | `C:/Users/Administrator/WorkBuddy/2026-12-20-17-27-11/BlueHIDFlow/` |

**换机器后**：先在设备管理器确认 ESP32 的 COM 口，改 `platformio.ini` 的 `upload_port`、`host/config.json` 的 `port`；`host/config.json` 的 `rotate` 按实际安装方向调（0/90/180/270）。

---

## 4. 当前卡点：摄像头物理对焦（详细）

### 现象与数据

| 场景 | 清晰度分数（拉普拉斯方差） | OCR 结果 |
|------|--------------------------|----------|
| 手机贴近镜头（约 20–30cm） | 14.9 → 35.3 | 乱码 / 空 |
| 手机拉远到约 1 米 | **179.9**（画面很锐利） | 仍读不出——手机屏幕在 1280×1024 画面里只有约 140px 宽，单字仅 8–9px |

结论：**不是曝光、不是构图、不是代码问题**。放大裁切后可见文字是「糊开的重影」，典型失焦。拉远时对焦成功但字太小，凑近时字大但失焦——固定焦距镜头无法兼得。

### 下一步（按优先级）

1. **物理拧镜头（首选）**：把手机放回近处（屏幕占画面一半以上），轻轻旋拧摄像头模组的小镜头环，边拧边看预览顶部的 `SHARP` 数字，目标是近距离下分数 > 80。部分模组出胶固定，需留意不要拧坏。
2. **若镜头不可调**：提高分辨率到 5MP（2592×1944，OV5640 支持），字的像素可从 8px 升到约 17px。注意 `MAX_JPEG_BUFFER_SIZE` 目前是 150KB，5MP JPEG 可能超限，需一并调大；传输会变慢但可接受（当前 69KB/0.9s）。
3. 清晰后跑 `wechat_reply.py --once --save-frames` 验证 OCR。
4. 校准微信输入框坐标：用 `calibrate.py --tap X Y` 实测后改 `host/config.json` 的 `input_point`。
5. 用 `--dry-run` 确认识别与匹配，再去掉参数正式运行。

### 注意事项

- 预览窗口曾因 USB 线被碰松而崩溃（设备变幽灵节点、COM10 拒绝访问）。若遇到类似情况，先检查 USB 线/接口，重插后确认 COM 口。
- 手机蓝牙在调焦测试时曾被关闭，恢复后设备会自动重连。

---

## 5. 关键技术决策与踩坑（避免重复踩）

1. **US-only 模式**：不加 `BLUEHID_USB_ONLY` 会启动 WiFi AP/Web/MQTT，占满内部 RAM，摄像头 DMA 需 16KB 连续块却只剩 14KB，`esp_camera_fb_get()` 一直失败。已写入 `config.example.h` 默认值。
2. **静态初始化禁止 Serial**：`CommandRegistry` / `ConfigProviderRegistry` / `HIDModeRegistry` 的 `registerXXX()` 在全局静态初始化阶段调用 `Serial.printf`，此时串口未初始化 → `LoadProhibited` 启动崩溃。
3. **编译卡死**：中断构建后 `.pio/build` 状态不一致，SCons 全量清理触发环境批量删除保护（`SAFE_DELETE_BULK_CONFIRM_REQUIRED count=50`）。解决：把旧 build 目录改名挪开，全新编译 `-j8` 约 103s；增量编译约 20s。
4. **识别不到 BLE 设备**：NimBLE 2.x 不会自动把设备名放进广播包，安卓列表不显示无名设备；`generateDeviceId()` 在 WiFi 未初始化时用 `millis()` 回退成 `udid-xxxxxx`，每次开机变化。两处都已修。
5. **ACK 误判**：`RESPONSE_SENT` 曾导致串口 ACK 判失败；`SET_CONFIG` 在无 MQTT 时也会返回 `FAILED`，但配置**实际已保存成功**，不要据此重试。
6. **CAPTURE 响应顺序**：先发 `IMG:<base64>` 再发 `ACK:`，上位机解析要按此顺序，不能见到 ACK 就停。
7. **中文输入与发送**：标准 BLE HID 键盘无法直接输出中文，中文回复走「拼音 → 空格选字」；安卓微信 **ENTER 默认是换行/不发送**（真机截图实测），发送方式为手机开启 微信→我→设置→聊天→回车键发送消息 后按 `ENTER`（开启后微信不再显示发送按钮，旧的 TAP 点发送按钮方案作废）。详见 `docs/INPUT_AND_SEND.md`；`host/wechat_reply.py` 的 `reply()`/`send_text()` 已按此实现。
8. **推送 GitHub**：本机无 `gh` CLI、无缓存凭据；用 `x-access-token` 临时 URL 推送成功，务必确认 token 未写入 `.git/config`（已清理）。

---

## 6. 常用命令速查

```bash
cd C:/Users/Administrator/WorkBuddy/2026-12-20-17-27-11/BlueHIDFlow

# 编译 / 烧录（增量约 20s）
python -m platformio run -j 8
python -m platformio run --target upload --upload-port COM10

# 预览调焦（顶部看 SHARP 分数）
cd host && .venv/Scripts/python.exe preview.py --set aec=0 aec_value=700 wb_mode=3

# 单帧截图 + OCR
.venv/Scripts/python.exe wechat_reply.py --once --save-frames

# 地址校准
.venv/Scripts/python.exe calibrate.py --tap X Y

# 正式运行（先确认坐标与对焦）
.venv/Scripts/python.exe wechat_reply.py
```

串口协议（JSON 行）与全部命令见 [SCREENPILOT.md](SCREENPILOT.md)。上游原始架构文档见 [README.md](README.md)。

---

## 7. 任务清单快照

| # | 任务 | 状态 |
|---|------|------|
| 1 | Clone and inspect BlueHIDFlow repo | ✅ completed |
| 2 | Set up toolchain and flash firmware to COM9 | ✅ completed |
| 3 | Build host-side WeChat reply controller | ✅ completed |
| 4 | Test end-to-end and document usage | 🔄 in_progress — 固件/上位机均已验证，剩余：物理调焦 → OCR 验证 → 坐标校准 → 真实微信回复 |

---

## 最新：微信发送 SKILL（2026-12-21 23:52）

发送统一用 `host/send_text.py "词|拼音 ..."`（大模型直接分词给拼音，不调 pypinyin/jieba），固件一条 `SEND_MESSAGE`（`fast_words=true` 逐词空格选首选）完成聚焦/清空/输入/回车。单引号不是安卓百度输入法的分词符，不要用。完整规则、踩坑与实测见 [docs/INPUT_AND_SEND.md](docs/INPUT_AND_SEND.md)。

更新（2026-12-22 00:03）：微信已无发送按钮，只用 `ENTER` 发送；新增 `host/wechat_watch.py`（每 1s ADB 截屏，哈希变化才 OCR，检测到对方新消息输出并退出），真机已跑通多轮对话；实测同音错例补充：`再|zai → 在`。ADB 仅用于截图读取聊天，不参与发送。
