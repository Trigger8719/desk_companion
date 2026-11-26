#!/bin/sh
# Start the desk companion fullscreen (for the Raspberry Pi touchscreen).
cd "$(dirname "$0")" || exit 1
exec python3 main.py --fullscreen "$@"
