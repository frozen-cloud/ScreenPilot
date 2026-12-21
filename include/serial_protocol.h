// BlueHIDFlow - USB serial command transport
#ifndef SERIAL_PROTOCOL_H
#define SERIAL_PROTOCOL_H

#include <Arduino.h>

class SerialProtocol {
public:
    void loop();
private:
    String _line;
};

extern SerialProtocol serialProtocol;

#endif // SERIAL_PROTOCOL_H
