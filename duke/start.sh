#!/bin/sh
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
# DUKE — no-Docker start script (Docker is optional, never required).
# Usage:
#   ./start.sh            run the end-to-end demo
#   ./start.sh serve      start the local dashboard on port 8785
#   ./start.sh <args>     pass any CLI command, e.g. ./start.sh capabilities
set -e
cd "$(dirname "$0")"
if [ "$1" = "serve" ]; then
  exec python3 -m duke serve --port "${2:-8785}"
elif [ $# -eq 0 ]; then
  exec python3 -m duke demo
else
  exec python3 -m duke "$@"
fi
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
