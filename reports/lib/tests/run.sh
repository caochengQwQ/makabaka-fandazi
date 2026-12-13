#!/usr/bin/env bash
# lib 离线回归（不连机器人）
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$here/../../rosenv.sh" >/dev/null 2>&1
exec python3 -u "$here/test_offline.py" "$@"
