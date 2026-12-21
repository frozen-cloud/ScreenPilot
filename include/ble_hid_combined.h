// BlueHIDFlow - Combined BLE HID (keyboard + mouse + consumer in one device)
// Uses NimBLEHIDDevice directly so a single pairing gives both input types.
#ifndef BLE_HID_COMBINED_H
#define BLE_HID_COMBINED_H

#include <Arduino.h>

class CombinedHID {
public:
    CombinedHID();

    bool begin(const char* deviceName, uint16_t screenW, uint16_t screenH,
               float pixelsPerHidUnit, uint16_t moveDelayMs);
    void end();
    bool isConnected() const;
    bool isPaired() const;

    // ---- keyboard ----
    void typeString(const char* text);
    void tapKey(uint8_t hidKey, uint8_t modifier = 0);
    void tapMedia(uint16_t consumerUsage);
    void releaseAll();

    // ---- mouse (relative reports; absolute target via home-then-move) ----
    void moveHID(int8_t dx, int8_t dy);
    void moveToHID(int16_t dx, int16_t dy, uint16_t durationMs = 0);
    void moveToScreen(uint16_t screenX, uint16_t screenY);
    void clickLeft(uint16_t durationMs = 50);
    void pressLeft();
    void releaseLeft();

    // ---- config ----
    void setScreenSize(uint16_t w, uint16_t h);
    void setHIDSensitivity(float s);
    void setMoveDelay(uint16_t d);

private:
    void sendKeyboard(uint8_t modifier, uint8_t key);
    void sendMouse(uint8_t buttons, int8_t dx, int8_t dy, int8_t wheel);
    void sendConsumer(uint16_t usage);
    void sendKeyChar(char c);

    bool _ready = false;
    bool _leftDown = false;
    uint16_t _screenW = 1080;
    uint16_t _screenH = 2400;
    float _pixelsPerUnit = 2.5f;
    uint16_t _moveDelay = 100;

    struct Impl;
    Impl* _impl = nullptr;
};

#endif // BLE_HID_COMBINED_H
