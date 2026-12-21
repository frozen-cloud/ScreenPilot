// BlueHIDFlow - USB serial command transport
// Host sends one JSON command per line; device replies with ACK:<json>.
#include "serial_protocol.h"
#include "command_handler.h"
#include <ArduinoJson.h>

SerialProtocol serialProtocol;

void SerialProtocol::loop() {
    while (Serial.available()) {
        char c = (char)Serial.read();
        if (c == '\n') {
            String line = _line;
            _line = "";
            line.trim();
            if (line.length() == 0) continue;

            // Keep debug log lines out of the host parser.
            Serial.printf("[Serial] cmd: %s\n", line.c_str());

            // Old-format commands rely on message_id being set externally (MQTT callback).
            JsonDocument doc;
            if (deserializeJson(doc, line) == DeserializationError::Ok) {
                const char* id = doc["message_id"].as<const char*>();
                if (!id || !*id) id = doc["id"].as<const char*>();
                if (id && strlen(id) > 0) cmdHandler.setLastMessageId(id);
            }
            handleCommand(line.c_str());

            JsonDocument ack;
            CommandResult r = cmdHandler.getLastResult();
            ack["status"] = (r == SUCCESS || r == RESPONSE_SENT) ? "SUCCESS" : "FAILED";
            ack["message_id"] = cmdHandler.getLastMessageId();
            if (r != SUCCESS) ack["result"] = (int)r;
            String out;
            serializeJson(ack, out);
            Serial.print("ACK:");
            Serial.println(out);
        } else if (c != '\r') {
            if (_line.length() < 8192) _line += c;
        }
    }
}
