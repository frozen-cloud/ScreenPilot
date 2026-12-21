// BlueHIDFlow 命令注册表实现
#include "command_registry.h"

CommandRegistry& CommandRegistry::instance() {
    static CommandRegistry registry;
    return registry;
}

void CommandRegistry::registerCommand(ICommand* cmd) {
    // NOTE: no Serial output here - commands self-register during static
    // initialization, before Serial.begin() has run.
    if (_count >= MAX_COMMANDS) return;
    _commands[_count++] = cmd;
}

ICommand* CommandRegistry::find(const char* name) {
    for (int i = 0; i < _count; i++) {
        if (strcmp(_commands[i]->name(), name) == 0) {
            return _commands[i];
        }
    }
    return nullptr;
}

void CommandRegistry::forEach(void (*callback)(ICommand*)) {
    for (int i = 0; i < _count; i++) {
        callback(_commands[i]);
    }
}