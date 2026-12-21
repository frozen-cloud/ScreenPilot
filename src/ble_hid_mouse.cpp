// BlueHIDFlow BLE HID - legacy mouse factory stubs (library-free)
// Mouse input is provided by CombinedHID in ble_hid_combined.cpp.
#include "ble_hid.h"

IMouseImpl* BLEHIDDevice::createMouseImpl(const char* name, const char* manufacturer,
                                          uint16_t sw, uint16_t sh, float sens, uint16_t delay) {
    (void)name; (void)manufacturer; (void)sw; (void)sh; (void)sens; (void)delay;
    return nullptr;  // legacy mouse mode requires HijelHID; use COMBINED instead
}

void BLEHIDDevice::destroyMouseImpl(IMouseImpl* p) { delete p; }
