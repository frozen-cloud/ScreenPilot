// BlueHIDFlow 聊天发送复合命令
// SEND_MESSAGE：一次串口往返完成 聚焦输入框 → 清空 → 逐段输入(拼音+空格选字) → 发送
//
// 参数（params，全部可选，除 segments/text 二选一）：
//   focus: [x,y]        先点击输入框聚焦（COMBINED 模式）
//   focus_wait: ms      点击后等待输入法弹出/光标就位（默认 1000）
//   clear: N            连按 N 次退格清空已有内容（默认 0）
//   segments: ["..."...] 逐段用键盘输入的字符串（拼音或 ASCII）
//   text: "..."         等价于单个 segment
//   confirm: "space"|"enter"|"none"  每段输入后按的确认键（默认 space，用于拼音选字）
//   seg_wait: ms        输入完一段到按确认键之间的等待（默认 160）
//   send: "enter"|"tap"|"none"       发送方式（默认 enter）
//   send_point: [x,y]   send=tap 时先按 BACK 收键盘再点发送按钮
//   fast_words: true    逐词输入模式：每个 segment 是一个词组的拼音，
//                       打完等 140..240ms 按空格，词间只等 80..160ms（连续打字节奏）
//   说明：Android 百度输入法的单引号不是分词符（会变成字面标点 ‘），
//         分词靠“一词一输入 + 空格选首选”，由大模型直接输出分词后的拼音。
#include "command_registry.h"
#include "command_context.h"
#include "ble_hid.h"
#include "config_manager.h"
#include "mqtt_client.h"
#include <esp_random.h>

// Human-like pacing between actions: 300-500ms, flat range, no outlier and
// no fixed rhythm. (A previous 10% 600-900ms outlier made the flow feel slow.)
static inline uint32_t wxRandRange(uint32_t lo, uint32_t hi) {
    if (hi <= lo) return lo;
    return lo + (esp_random() % (hi - lo + 1));
}
static inline void wxActionGap() {
    delay(wxRandRange(300, 500));
}

// 固件内打印各阶段耗时，便于烧录后对照/排查；日志行会被上位机忽略。
static inline uint32_t wxSince(uint32_t t0) { return (uint32_t)(millis() - t0); }

class SendMessageCommand : public ICommand {
public:
    const char* name() const override { return "SEND_MESSAGE"; }

    CommandResult execute(CommandContext& ctx) override {
        Serial.println("CMD: ===== 执行 SEND_MESSAGE =====");

        if (ctx.hid.getCurrentMode() != HIDMode::COMBINED) {
            Serial.println("CMD: 错误 - SEND_MESSAGE 需要 COMBINED 模式（键鼠合一）");
            return FAILED;
        }
        if (!ctx.hid.isConnected()) {
            Serial.println("CMD: 错误 - BLE 未连接");
            return FAILED;
        }
        if (!ctx.params || strlen(ctx.params) == 0) {
            Serial.println("CMD: 错误 - params 为空");
            return FAILED;
        }

        JsonDocument doc;
        if (!ctx.parseParams(doc)) return FAILED;
        JsonObject p = doc.as<JsonObject>();

        uint32_t tStart = millis();
        uint32_t tStage = tStart;
        ctx.ensureScreenConfig();

        // 1) 聚焦输入框
        // focus 点击时长传 0 -> 固件随机 45..90ms；等待输入法弹出用拟人动作间隔
        // 300..500ms（10% 概率 600..900ms），不再固定 1000ms。
        if (p["focus"].is<JsonArray>()) {
            JsonArray f = p["focus"].as<JsonArray>();
            if (f.size() < 2) return INVALID_PARAMS;
            uint16_t fx = (uint16_t)f[0].as<int>();
            uint16_t fy = (uint16_t)f[1].as<int>();
            Serial.printf("CMD: 聚焦输入框 TAP(%u,%u)\n", fx, fy);
            if (!ctx.hid.tapAbsolute(fx, fy, 0)) {
                Serial.println("CMD: 聚焦点击失败");
                return FAILED;
            }
            int waitMs = p["focus_wait"] | 0;
            if (waitMs > 0) delay(waitMs);
            else            wxActionGap();   // 等键盘弹出/光标就位
            Serial.printf("CMD: 阶段 聚焦 耗时 %lu ms\n", (unsigned long)wxSince(tStage));
            tStage = millis();
        }

        // 2) 清空残留
        int clear = p["clear"] | 0;
        if (clear > 0) {
            if (clear > 120) clear = 120;
            Serial.printf("CMD: 退格清空 x%d\n", clear);
            // sendKeyboard 自身每次已含 25..60ms 键间间隔，这里不再叠加等待
            for (int i = 0; i < clear; ++i) {
                ctx.hid.keyPress((uint16_t)KeyCode::BACKSPACE);
            }
            wxActionGap();
            Serial.printf("CMD: 阶段 清空 x%d 耗时 %lu ms\n", clear, (unsigned long)wxSince(tStage));
            tStage = millis();
        }

        // 3) 逐段输入 + 确认键选字
        const char* confirmStr = p["confirm"] | "space";
        uint16_t confirmKey = 0;
        if (strcmp(confirmStr, "space") == 0)      confirmKey = (uint16_t)KeyCode::SPACE;
        else if (strcmp(confirmStr, "enter") == 0) confirmKey = (uint16_t)KeyCode::ENTER;
        int segWait = p["seg_wait"] | 0;
        bool fastWords = p["fast_words"] | false;

        auto typeSeg = [&](const char* s) -> bool {
            Serial.printf("CMD: segment: %s\n", s);
            if (!ctx.hid.typeString(s)) return false;
            if (confirmKey != 0) {
                // 输入完到按确认键（选字）：普通模式 200..350ms；逐词模式 140..240ms
                if (segWait > 0) delay(segWait);
                else if (fastWords) delay(wxRandRange(140, 240));
                else                delay(wxRandRange(200, 350));
                ctx.hid.keyPress(confirmKey);
                if (fastWords) {
                    // 逐词连续输入：词间只留打字节奏 80..160ms，不插入长动作间隔
                    delay(wxRandRange(80, 160));
                } else {
                    wxActionGap();
                }
            }
            return true;
        };

        if (p["segments"].is<JsonArray>()) {
            JsonArray segs = p["segments"].as<JsonArray>();
            for (JsonVariant v : segs) {
                const char* s = v.as<const char*>();
                if (!s || !*s) continue;
                if (!typeSeg(s)) {
                    Serial.println("CMD: 输入失败");
                    return FAILED;
                }
            }
        } else if (p["text"].is<const char*>()) {
            const char* s = p["text"].as<const char*>();
            if (!typeSeg(s)) return FAILED;
        } else {
            Serial.println("CMD: 错误 - 需要 segments 或 text");
            return INVALID_PARAMS;
        }

        Serial.printf("CMD: 阶段 输入 %lu ms\n", (unsigned long)wxSince(tStage));
        tStage = millis();

        // 4) 发送
        const char* sendMode = p["send"] | "enter";
        if (strcmp(sendMode, "enter") == 0) {
            Serial.println("CMD: 回车发送 (ENTER)");
            wxActionGap();              // 打完字到按回车：拟人间隔 300..500ms
            ctx.hid.keyPress((uint16_t)KeyCode::ENTER);
            // 发送后不再干等：keyPress 已含松开后的 25..60ms，ACK 立即返回
        } else if (strcmp(sendMode, "tap") == 0 && p["send_point"].is<JsonArray>()) {
            JsonArray sp = p["send_point"].as<JsonArray>();
            if (sp.size() < 2) return INVALID_PARAMS;
            Serial.println("CMD: 收起键盘并点击发送按钮");
            wxActionGap();
            ctx.hid.keyPress((uint16_t)KeyCode::BACK);
            delay(wxRandRange(320, 420));   // 等键盘收起动画
            ctx.hid.tapAbsolute((uint16_t)sp[0].as<int>(), (uint16_t)sp[1].as<int>(), 0);
        } else {
            Serial.printf("CMD: 不发送 (send=%s)\n", sendMode);
        }

        Serial.printf("CMD: SEND_MESSAGE 完成，总耗时 %lu ms\n", (unsigned long)wxSince(tStart));
        return SUCCESS;
    }
};
REGISTER_COMMAND(SendMessageCommand)
