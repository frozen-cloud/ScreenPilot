// BlueHIDFlow - CAPTURE command (USB serial JPEG frame)
#include "command_registry.h"
#include "command_context.h"
#include "camera_server.h"
#include <esp_heap_caps.h>

static const char B64[] =
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

static void writeBase64(const uint8_t* data, size_t len) {
    size_t outLen = ((len + 2) / 3) * 4;
    char* out = (char*)ps_malloc(outLen + 1);
    if (!out) out = (char*)malloc(outLen + 1);
    if (!out) {
        Serial.println("ERR:base64 alloc failed");
        return;
    }

    size_t o = 0;
    size_t i = 0;
    while (i + 2 < len) {
        uint32_t v = ((uint32_t)data[i] << 16) | ((uint32_t)data[i + 1] << 8) | data[i + 2];
        out[o++] = B64[(v >> 18) & 63];
        out[o++] = B64[(v >> 12) & 63];
        out[o++] = B64[(v >> 6) & 63];
        out[o++] = B64[v & 63];
        i += 3;
    }
    size_t rem = len - i;
    if (rem == 1) {
        uint32_t v = (uint32_t)data[i] << 16;
        out[o++] = B64[(v >> 18) & 63];
        out[o++] = B64[(v >> 12) & 63];
        out[o++] = '=';
        out[o++] = '=';
    } else if (rem == 2) {
        uint32_t v = ((uint32_t)data[i] << 16) | ((uint32_t)data[i + 1] << 8);
        out[o++] = B64[(v >> 18) & 63];
        out[o++] = B64[(v >> 12) & 63];
        out[o++] = B64[(v >> 6) & 63];
        out[o++] = '=';
    }

    Serial.print("IMG:");
    Serial.write((const uint8_t*)out, o);
    Serial.println();
    free(out);
}

class CaptureCommand : public ICommand {
public:
    const char* name() const override { return "CAPTURE"; }

    CommandResult execute(CommandContext& ctx) override {
        if (!cameraServer.isCameraReady()) {
            Serial.println("ERR:camera not ready");
            return FAILED;
        }
        if (!cameraServer.captureFrame()) {
            Serial.println("ERR:capture failed");
            return FAILED;
        }
        writeBase64(cameraServer.getFrameBuffer(), cameraServer.getFrameSize());
        return SUCCESS;
    }
};
REGISTER_COMMAND(CaptureCommand)

class CameraStatusCommand : public ICommand {
public:
    const char* name() const override { return "CAMERA_STATUS"; }

    CommandResult execute(CommandContext& ctx) override {
        Serial.printf("CAM: ready=%d framebuf=%p\n",
                      cameraServer.isCameraReady() ? 1 : 0,
                      cameraServer.getFrameBuffer());
        return SUCCESS;
    }
};
REGISTER_COMMAND(CameraStatusCommand)

// CAM_SET: 实时调节传感器参数，例如 {"aec":0,"aec_value":200,"brightness":-1}
class CameraSetCommand : public ICommand {
public:
    const char* name() const override { return "CAM_SET"; }

    CommandResult execute(CommandContext& ctx) override {
        if (!ctx.params || strlen(ctx.params) == 0) {
            Serial.println("CMD: 错误 - CAM_SET 需要参数对象");
            return FAILED;
        }
        JsonDocument doc;
        if (!ctx.parseParams(doc)) return FAILED;
        JsonObject obj = doc.as<JsonObject>();
        if (obj.isNull()) return FAILED;

        bool any = false;
        bool ok = true;
        for (JsonPair kv : obj) {
            const char* key = kv.key().c_str();
            int value = kv.value().as<int>();
            if (strcmp(key, "resolution") == 0) {
                static const uint16_t dims[8][2] = {
                    {320, 240}, {640, 480}, {800, 600}, {1024, 768},
                    {1280, 960}, {1600, 1200}, {2048, 1536}, {2560, 1920}};
                int idx = value < 0 ? 0 : (value > 7 ? 7 : value);
                cameraServer.setResolution(dims[idx][0], dims[idx][1]);
                Serial.printf("CAM_SET resolution=%d (%dx%d)\n", idx, dims[idx][0], dims[idx][1]);
                any = true;
                continue;
            }
            int ret = cameraServer.setSensorParam(key, value);
            Serial.printf("CAM_SET %s=%d -> %d\n", key, value, ret);
            any = true;
            if (ret < 0) ok = false;
        }
        return (any && ok) ? SUCCESS : FAILED;
    }
};
REGISTER_COMMAND(CameraSetCommand)
