// BlueHIDFlow BLE HID - keyboard key mapping (library-free)
// The COMBINED mode uses ble_hid_combined.cpp; these mappings are shared.
#include "ble_hid.h"

IKeyboardImpl* BLEHIDDevice::createKeyboardImpl(const char* name, const char* manufacturer) {
    (void)name; (void)manufacturer;
    return nullptr;  // legacy keyboard mode requires HijelHID; use COMBINED instead
}

void BLEHIDDevice::destroyKeyboardImpl(IKeyboardImpl* p) { delete p; }

// Standard HID keyboard page 0x07 scancodes
uint8_t BLEHIDDevice::mapKeyCodeToHID(KeyCode code) {
    switch (code) {
        case KeyCode::ENTER:      return 0x28;
        case KeyCode::ESCAPE:     return 0x29;
        case KeyCode::BACKSPACE:  return 0x2A;
        case KeyCode::DELETE_KEY: return 0x4C;
        case KeyCode::TAB:        return 0x2B;
        case KeyCode::SPACE:      return 0x2C;
        case KeyCode::UP:         return 0x52;
        case KeyCode::DOWN:       return 0x51;
        case KeyCode::LEFT:       return 0x50;
        case KeyCode::RIGHT:      return 0x4F;
        case KeyCode::PAGE_UP:    return 0x4B;
        case KeyCode::PAGE_DOWN:  return 0x4E;
        case KeyCode::F1:         return 0x3A;
        case KeyCode::F2:         return 0x3B;
        case KeyCode::F3:         return 0x3C;
        case KeyCode::F4:         return 0x3D;
        case KeyCode::F5:         return 0x3E;
        case KeyCode::F6:         return 0x3F;
        case KeyCode::F7:         return 0x40;
        case KeyCode::F8:         return 0x41;
        case KeyCode::F9:         return 0x42;
        case KeyCode::F10:        return 0x43;
        case KeyCode::F11:        return 0x44;
        case KeyCode::F12:        return 0x45;
        default:                  return 0;
    }
}

// Consumer page 0x0C usages
uint16_t BLEHIDDevice::mapKeyCodeToMediaKey(KeyCode code) {
    switch (code) {
        case KeyCode::VOLUME_UP:    return 0x00E9;
        case KeyCode::VOLUME_DOWN:  return 0x00EA;
        case KeyCode::MUTE:         return 0x00E2;
        case KeyCode::PLAY_PAUSE:   return 0x00CD;
        case KeyCode::NEXT_TRACK:   return 0x00B5;
        case KeyCode::PREV_TRACK:   return 0x00B6;
        case KeyCode::HOME:         return 0x0223;  // AC Home
        case KeyCode::BACK:         return 0x0224;  // AC Back
        case KeyCode::BROWSER_BACK: return 0x0224;
        case KeyCode::BROWSER_HOME: return 0x0223;
        case KeyCode::DPAD_CENTER:  return 0x0214;  // AC Select
        default:                    return 0;
    }
}
