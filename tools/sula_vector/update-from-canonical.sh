#!/usr/bin/env bash
# Stage a fixed, manifest-verified revision. All supplied roots succeed or roll back.
set -euo pipefail
exec python3 "$(dirname "$0")/upgrade.py" "$@"
