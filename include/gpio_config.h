#ifndef GPIO_CONFIG_H
#define GPIO_CONFIG_H

#include <Arduino.h>

// ============================================================
// BlueHIDFlow ESP32-S3 GPIO 统一管脚分配表
// 硬件: ESP32-S3-N16R8 (16MB Flash, 8MB PSRAM)
// ============================================================
//
// 模块接线概览:
// ┌──────────────┬──────────────────────────────────────┐
// │    模块       │              GPIO                     │
// ├──────────────┼──────────────────────────────────────┤
// │  OV2640      │ 详见 Camera 分区                    │
// │  蜂鸣器       │ GPIO8 (PWM)                        │
// │  LED 状态灯  │ R=GPIO3, G=GPIO4, B=GPIO5          │
// └──────────────┴──────────────────────────────────────┘
//
// 注意事项:
// - GPIO6~11 用于内置 Flash/PSRAM，不可占用
// - GPIO12/13/14 可用，但部分引脚有上下拉要求
// - Strapping 引脚( GPIO0/46/47/48 )在某些组合下可能影响启动
// ============================================================

// ============================================================
// OV5640 摄像头模块 (板载 DVP 接口) - ESP32-S3-CAM N16R8
// 板级固定接线，与 esp32-camera 的 CAMERA_MODEL_ESP32S3_WROOM 一致
//   - PWDN / RESET 板内未引出，均为 -1
//   - XCLK 由 ESP32 输出 20MHz
// ============================================================
#define CAM_PWDN    -1      // 掉电控制（板内接GND）
#define CAM_RESET   -1      // 复位（板内未使用）
#define CAM_XCLK    15      // 系统时钟输出 (ESP32→Camera)
#define CAM_SIOD    4       // SCCB SDA
#define CAM_SIOC    5       // SCCB SCL
#define CAM_Y9      16      // D7
#define CAM_Y8      17      // D6
#define CAM_Y7      18      // D5
#define CAM_Y6      12      // D4
#define CAM_Y5      10      // D3
#define CAM_Y4      8       // D2
#define CAM_Y3      9       // D1
#define CAM_Y2      11      // D0
#define CAM_VSYNC   6       // 垂直同步
#define CAM_HREF    7       // 水平参考
#define CAM_PCLK    13      // 像素时钟

// ============================================================
// 蜂鸣器 (无源压电蜂鸣器，PWM 控制)
// ============================================================
#define BUZZER_PIN       8       // GPIO8 (支持 PWM/LEDC)

// ============================================================
// LED 状态指示灯 (共阴 RGB LED，低电平点亮)
// ============================================================
#define LED_R_PIN        3       // 红色 LED (错误/异常/MQTT断开)
#define LED_G_PIN        4       // 绿色 LED (正常运行/MQTT已连接)
#define LED_B_PIN        5       // 蓝色 LED (设备忙)

// ============================================================
// 辅助宏：初始化所有 GPIO
// ============================================================
#define GPIO_INIT_BUZZER()   pinMode(BUZZER_PIN, OUTPUT)
#define GPIO_INIT_LED_R()    pinMode(LED_R_PIN, OUTPUT)
#define GPIO_INIT_LED_G()    pinMode(LED_G_PIN, OUTPUT)
#define GPIO_INIT_LED_B()    pinMode(LED_B_PIN, OUTPUT)

#define GPIO_LED_R_ON()      digitalWrite(LED_R_PIN, LOW)
#define GPIO_LED_R_OFF()     digitalWrite(LED_R_PIN, HIGH)
#define GPIO_LED_G_ON()      digitalWrite(LED_G_PIN, LOW)
#define GPIO_LED_G_OFF()     digitalWrite(LED_G_PIN, HIGH)
#define GPIO_LED_B_ON()      digitalWrite(LED_B_PIN, LOW)
#define GPIO_LED_B_OFF()     digitalWrite(LED_B_PIN, HIGH)

#define GPIO_LED_ALL_OFF()   do { GPIO_LED_R_OFF(); GPIO_LED_G_OFF(); GPIO_LED_B_OFF(); } while(0)

#endif // GPIO_CONFIG_H
