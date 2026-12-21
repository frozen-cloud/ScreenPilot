// BlueHIDFlow - Combined BLE HID implementation
// Single HID service, three input reports: keyboard(1), mouse(2), consumer(3).
#include "ble_hid_combined.h"

#include <NimBLEDevice.h>
#include <NimBLEHIDDevice.h>
#include <esp_random.h>   // esp_random() for human-like randomized timing

// Human-like timing helpers (all random, no fixed rhythm).
// - mouse move packets: 35..60ms (must stay above the BLE connection interval,
//   otherwise NimBLE overwrites unsent reports and the cursor drifts/short-moves)
// - key press / hold:   15..30ms, key-to-key gap: 25..60ms
// - click hold:         45..90ms
static inline uint32_t randRange(uint32_t lo, uint32_t hi) {
    if (hi <= lo) return lo;
    return lo + (esp_random() % (hi - lo + 1));
}

// ---------------------------------------------------------------------------
// HID report descriptor: Keyboard + Mouse + Consumer Control
// ---------------------------------------------------------------------------
static const uint8_t COMBINED_REPORT_MAP[] = {
    // --- Keyboard, Report ID 1 ---
    0x05, 0x01,        // Usage Page (Generic Desktop)
    0x09, 0x06,        // Usage (Keyboard)
    0xA1, 0x01,        // Collection (Application)
    0x85, 0x01,        //   Report ID (1)
    0x05, 0x07,        //   Usage Page (Keyboard)
    0x19, 0xE0,        //   Usage Minimum (Left Control)
    0x29, 0xE7,        //   Usage Maximum (Right GUI)
    0x15, 0x00,        //   Logical Minimum (0)
    0x25, 0x01,        //   Logical Maximum (1)
    0x75, 0x01,        //   Report Size (1)
    0x95, 0x08,        //   Report Count (8)
    0x81, 0x02,        //   Input (Data,Var,Abs)
    0x75, 0x08,        //   Report Size (8)
    0x95, 0x01,        //   Report Count (1)
    0x81, 0x01,        //   Input (Const) - reserved
    0x05, 0x07,        //   Usage Page (Keyboard)
    0x19, 0x00,        //   Usage Minimum (0)
    0x29, 0x65,        //   Usage Maximum (101)
    0x15, 0x00,        //   Logical Minimum (0)
    0x25, 0x65,        //   Logical Maximum (101)
    0x75, 0x08,        //   Report Size (8)
    0x95, 0x06,        //   Report Count (6)
    0x81, 0x00,        //   Input (Data,Array)
    0x05, 0x08,        //   Usage Page (LED)
    0x19, 0x01,        //   Usage Minimum (Num Lock)
    0x29, 0x05,        //   Usage Maximum (Kana)
    0x15, 0x00,        //   Logical Minimum (0)
    0x25, 0x01,        //   Logical Maximum (1)
    0x75, 0x01,        //   Report Size (1)
    0x95, 0x05,        //   Report Count (5)
    0x91, 0x02,        //   Output (Data,Var,Abs)
    0x75, 0x03,        //   Report Size (3)
    0x95, 0x01,        //   Report Count (1)
    0x91, 0x01,        //   Output (Const)
    0xC0,              // End Collection

    // --- Mouse, Report ID 2 ---
    0x05, 0x01,        // Usage Page (Generic Desktop)
    0x09, 0x02,        // Usage (Mouse)
    0xA1, 0x01,        // Collection (Application)
    0x85, 0x02,        //   Report ID (2)
    0x09, 0x01,        //   Usage (Pointer)
    0xA1, 0x00,        //   Collection (Physical)
    0x05, 0x09,        //   Usage Page (Button)
    0x19, 0x01,        //   Usage Minimum (Button 1)
    0x29, 0x03,        //   Usage Maximum (Button 3)
    0x15, 0x00,        //   Logical Minimum (0)
    0x25, 0x01,        //   Logical Maximum (1)
    0x75, 0x01,        //   Report Size (1)
    0x95, 0x03,        //   Report Count (3)
    0x81, 0x02,        //   Input (Data,Var,Abs)
    0x75, 0x05,        //   Report Size (5)
    0x95, 0x01,        //   Report Count (1)
    0x81, 0x01,        //   Input (Const)
    0x05, 0x01,        //   Usage Page (Generic Desktop)
    0x09, 0x30,        //   Usage (X)
    0x09, 0x31,        //   Usage (Y)
    0x09, 0x38,        //   Usage (Wheel)
    0x15, 0x81,        //   Logical Minimum (-127)
    0x25, 0x7F,        //   Logical Maximum (127)
    0x75, 0x08,        //   Report Size (8)
    0x95, 0x03,        //   Report Count (3)
    0x81, 0x06,        //   Input (Data,Var,Rel)
    0xC0,              // End Collection (Physical)
    0xC0,              // End Collection (Application)

    // --- Consumer Control, Report ID 3 ---
    0x05, 0x0C,        // Usage Page (Consumer)
    0x09, 0x01,        // Usage (Consumer Control)
    0xA1, 0x01,        // Collection (Application)
    0x85, 0x03,        //   Report ID (3)
    0x15, 0x00,        //   Logical Minimum (0)
    0x26, 0x9C, 0x01,  //   Logical Maximum (412)
    0x75, 0x10,        //   Report Size (16)
    0x95, 0x01,        //   Report Count (1)
    0x09, 0x00,        //   Usage (Undefined)
    0x81, 0x00,        //   Input (Data,Array)
    0xC0               // End Collection
};

// ---------------------------------------------------------------------------
// ASCII -> HID keycode (US layout)
// ---------------------------------------------------------------------------
static uint8_t asciiToHID(char c, uint8_t* modifier) {
    *modifier = 0;
    if (c >= 'a' && c <= 'z') return 0x04 + (c - 'a');
    if (c >= 'A' && c <= 'Z') { *modifier = 0x02; return 0x04 + (c - 'A'); }
    if (c >= '1' && c <= '9') return 0x1E + (c - '1');
    if (c == '0') return 0x27;

    switch (c) {
        case ' ': return 0x2C;
        case '-': return 0x2D;
        case '=': return 0x2E;
        case '[': return 0x2F;
        case ']': return 0x30;
        case '\\': return 0x31;
        case ';': return 0x33;
        case '\'': return 0x34;
        case '`': return 0x35;
        case ',': return 0x36;
        case '.': return 0x37;
        case '/': return 0x38;
        case '\n': return 0x28;
        case '\t': return 0x2B;
        case '_': *modifier = 0x02; return 0x2D;
        case '+': *modifier = 0x02; return 0x2E;
        case '{': *modifier = 0x02; return 0x2F;
        case '}': *modifier = 0x02; return 0x30;
        case '|': *modifier = 0x02; return 0x31;
        case ':': *modifier = 0x02; return 0x33;
        case '"': *modifier = 0x02; return 0x34;
        case '~': *modifier = 0x02; return 0x35;
        case '<': *modifier = 0x02; return 0x36;
        case '>': *modifier = 0x02; return 0x37;
        case '?': *modifier = 0x02; return 0x38;
        case '!': *modifier = 0x02; return 0x1E;
        case '@': *modifier = 0x02; return 0x1F;
        case '#': *modifier = 0x02; return 0x20;
        case '$': *modifier = 0x02; return 0x21;
        case '%': *modifier = 0x02; return 0x22;
        case '^': *modifier = 0x02; return 0x23;
        case '&': *modifier = 0x02; return 0x24;
        case '*': *modifier = 0x02; return 0x25;
        case '(': *modifier = 0x02; return 0x26;
        case ')': *modifier = 0x02; return 0x27;
        default: return 0;
    }
}

// ---------------------------------------------------------------------------
// Pimpl internals (NimBLE types stay in this translation unit)
// ---------------------------------------------------------------------------
class ComboServerCallbacks : public NimBLEServerCallbacks {
public:
    void onConnect(NimBLEServer* server, NimBLEConnInfo& connInfo) override {
        Serial.println("[CombinedHID] host connected");
    }
    void onDisconnect(NimBLEServer* server, NimBLEConnInfo& connInfo, int reason) override {
        Serial.println("[CombinedHID] host disconnected - restart advertising");
        NimBLEDevice::getAdvertising()->start();
    }
};

struct CombinedHID::Impl {
    NimBLEServer* server = nullptr;
    NimBLEHIDDevice* hid = nullptr;
    NimBLECharacteristic* kbIn = nullptr;
    NimBLECharacteristic* mouseIn = nullptr;
    NimBLECharacteristic* consumerIn = nullptr;
};

CombinedHID::CombinedHID() : _impl(new Impl()) {}

bool CombinedHID::begin(const char* deviceName, uint16_t screenW, uint16_t screenH,
                        float pixelsPerHidUnit, uint16_t moveDelayMs) {
    if (_ready) return true;
    _screenW = screenW;
    _screenH = screenH;
    _pixelsPerUnit = pixelsPerHidUnit > 0 ? pixelsPerHidUnit : 2.5f;
    _moveDelay = moveDelayMs;

    NimBLEDevice::init(deviceName);
    NimBLEDevice::setSecurityAuth(true, false, false);  // bonding, Just Works

    _impl->server = NimBLEDevice::createServer();
    _impl->server->setCallbacks(new ComboServerCallbacks());
    _impl->hid = new NimBLEHIDDevice(_impl->server);

    _impl->kbIn = _impl->hid->getInputReport(1);
    _impl->mouseIn = _impl->hid->getInputReport(2);
    _impl->consumerIn = _impl->hid->getInputReport(3);

    _impl->hid->setManufacturer("AntGroup");
    _impl->hid->setPnp(0x02, 0x05AC, 0x0201, 0x0100);
    _impl->hid->setHidInfo(0x00, 0x01);
    _impl->hid->setReportMap((uint8_t*)COMBINED_REPORT_MAP, sizeof(COMBINED_REPORT_MAP));
    _impl->hid->setBatteryLevel(100);
    _impl->server->start();

    NimBLEAdvertising* adv = NimBLEDevice::getAdvertising();
    adv->setAppearance(0x03C1);  // HID Keyboard
    adv->addServiceUUID(_impl->hid->getHidService()->getUUID());
    // Some Android settings screens only show devices with an advertised name.
    adv->setName(deviceName);
    adv->enableScanResponse(true);
    adv->start();

    _ready = true;
    Serial.printf("[CombinedHID] started: %s, %ux%u, %.2f px/unit\n",
                  deviceName, screenW, screenH, _pixelsPerUnit);
    return true;
}

void CombinedHID::end() {
    if (!_ready) return;
    NimBLEDevice::getAdvertising()->stop();
    _ready = false;
    Serial.println("[CombinedHID] stopped");
}

bool CombinedHID::isConnected() const {
    return _ready && _impl->server && _impl->server->getConnectedCount() > 0;
}

bool CombinedHID::isPaired() const {
    return isConnected();  // bonded link; reports are accepted after connect
}

// ---------------- keyboard ----------------
void CombinedHID::sendKeyboard(uint8_t modifier, uint8_t key) {
    if (!_ready || !_impl->kbIn) return;
    uint8_t report[8] = {modifier, 0, key, 0, 0, 0, 0, 0};
    _impl->kbIn->setValue(report, 8);
    _impl->kbIn->notify();
    delay(randRange(15, 30));       // key held 15..30ms
    memset(report, 0, 8);
    _impl->kbIn->setValue(report, 8);
    _impl->kbIn->notify();
    delay(randRange(25, 60));       // gap before next key 25..60ms
}

void CombinedHID::sendKeyChar(char c) {
    uint8_t mod = 0;
    uint8_t key = asciiToHID(c, &mod);
    if (key) sendKeyboard(mod, key);
}

void CombinedHID::typeString(const char* text) {
    if (!text) return;
    for (const char* p = text; *p; ++p) sendKeyChar(*p);
}

void CombinedHID::tapKey(uint8_t hidKey, uint8_t modifier) {
    sendKeyboard(modifier, hidKey);
}

void CombinedHID::sendConsumer(uint16_t usage) {
    if (!_ready || !_impl->consumerIn) return;
    uint8_t report[2] = {(uint8_t)(usage & 0xFF), (uint8_t)(usage >> 8)};
    _impl->consumerIn->setValue(report, 2);
    _impl->consumerIn->notify();
    delay(25);
    report[0] = report[1] = 0;
    _impl->consumerIn->setValue(report, 2);
    _impl->consumerIn->notify();
    delay(25);
}

void CombinedHID::tapMedia(uint16_t usage) { sendConsumer(usage); }

void CombinedHID::releaseAll() {
    if (!_ready) return;
    uint8_t kb[8] = {0};
    _impl->kbIn->setValue(kb, 8);
    _impl->kbIn->notify();
    uint8_t ms[4] = {0};
    _impl->mouseIn->setValue(ms, 4);
    _impl->mouseIn->notify();
    _leftDown = false;
}

// ---------------- mouse ----------------
void CombinedHID::sendMouse(uint8_t buttons, int8_t dx, int8_t dy, int8_t wheel) {
    if (!_ready || !_impl->mouseIn) return;
    uint8_t report[4] = {buttons, (uint8_t)dx, (uint8_t)dy, (uint8_t)wheel};
    _impl->mouseIn->setValue(report, 4);
    _impl->mouseIn->notify();
}

void CombinedHID::moveHID(int8_t dx, int8_t dy) {
    sendMouse(_leftDown ? 0x01 : 0x00, dx, dy, 0);
    delay(_moveDelay);
}

void CombinedHID::moveToHID(int16_t dx, int16_t dy, uint16_t durationMs) {
    int16_t stepsX = abs(dx), stepsY = abs(dy);
    int16_t maxSteps = max(stepsX, stepsY);
    if (maxSteps == 0) return;
    // Break into chunks so each relative report stays within +/-127.
    int chunks = (maxSteps + 126) / 127;
    for (int i = 0; i < chunks; ++i) {
        int16_t cx = (int16_t)(dx / chunks);
        int16_t cy = (int16_t)(dy / chunks);
        if (cx > 127) cx = 127;
        if (cx < -127) cx = -127;
        if (cy > 127) cy = 127;
        if (cy < -127) cy = -127;
        sendMouse(_leftDown ? 0x01 : 0x00, (int8_t)cx, (int8_t)cy, 0);
        // Random 35..60ms per report: above the BLE connection interval so
        // every step is actually transmitted (faster gaps caused dropped steps).
        delay(durationMs ? max(1, (int)(durationMs / chunks)) : randRange(35, 60));
    }
}

void CombinedHID::moveToScreen(uint16_t screenX, uint16_t screenY) {
    if (screenX > _screenW) screenX = _screenW;
    if (screenY > _screenH) screenY = _screenH;

    // Home: drive cursor to top-left with repeated large negative moves.
    // Each report carries 127 units, so we need
    // ceil(max(screenW, screenH) / (127 * pixelsPerUnit)) steps (+2 margin)
    // to saturate the corner from anywhere on screen (22 steps @ 1px/unit).
    // Packets are 35..60ms apart (above BLE connection interval; 12..35ms
    // caused coalesced/dropped reports and TAP drift).
    int homeSteps = (int)(max(_screenW, _screenH) / (127.0f * _pixelsPerUnit)) + 5;
    if (homeSteps < 8) homeSteps = 8;
    for (int i = 0; i < homeSteps; ++i) {
        sendMouse(_leftDown ? 0x01 : 0x00, -127, -127, 0);
        delay(randRange(35, 60));
    }
    delay(randRange(40, 90));   // brief settle after reaching the corner

    int16_t tx = (int16_t)(screenX / _pixelsPerUnit);
    int16_t ty = (int16_t)(screenY / _pixelsPerUnit);
    moveToHID(tx, ty);
}

void CombinedHID::pressLeft() {
    _leftDown = true;
    sendMouse(0x01, 0, 0, 0);
}

void CombinedHID::releaseLeft() {
    _leftDown = false;
    sendMouse(0x00, 0, 0, 0);
}

void CombinedHID::clickLeft(uint16_t durationMs) {
    pressLeft();
    // durationMs == 0 -> human-like random click hold 45..90ms
    delay(durationMs ? durationMs : randRange(45, 90));
    releaseLeft();
}

// ---------------- config ----------------
void CombinedHID::setScreenSize(uint16_t w, uint16_t h) { _screenW = w; _screenH = h; }
void CombinedHID::setHIDSensitivity(float s) { if (s > 0) _pixelsPerUnit = s; }
void CombinedHID::setMoveDelay(uint16_t d) { _moveDelay = d; }
