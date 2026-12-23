#!/bin/bash
# Input Guard for macOS: install, change settings, uninstall. Options: ./install.sh --help
if [ "$(uname)" != "Darwin" ]; then echo "This installer is for macOS. On Windows use install.ps1."; exit 1; fi
if [ "$(id -u)" = "0" ]; then echo "Run this without sudo."; exit 1; fi
if ! /usr/bin/xcode-select -p >/dev/null 2>&1; then
  echo "Apple's command line tools (they include Python) are needed. Click Install in the window that opens, then run this again."
  /usr/bin/xcode-select --install; exit 1
fi
exec /usr/bin/python3 "$(cd "$(dirname "$0")" && pwd)/mac/install.py" "$@"
