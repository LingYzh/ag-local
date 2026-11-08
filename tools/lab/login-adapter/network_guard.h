#pragma once
// Called inside the host's active Detours transaction. No Winsock types leak
// through this interface; initialization does not start Winsock or threads.
using LoggerFn = void (*)(const char* op, long result);
bool AttachNetworkGuards(LoggerFn logger);
