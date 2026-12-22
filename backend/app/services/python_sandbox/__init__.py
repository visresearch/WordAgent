"""Private protocol limits shared by the Python tool and its isolated worker."""

MAX_QUERY = 32 * 1024
MAX_OUTPUT = 32 * 1024
MAX_PNG_BYTES = 8 * 1024 * 1024
MAX_REPLY = 12 * 1024 * 1024
