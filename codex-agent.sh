#!/usr/bin/env bash
# Start Codex in this project with the robot MCP (lite_robot) authenticated.
# Loads the MCP bearer token the same way reports/rosenv.sh does, then execs codex.
# Usage: ./codex-agent.sh [codex args...]
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
IFS= read -r MCP_AUTH_TOKEN < "$HOME/.config/lite-mcp/robot.token" || { echo "missing ~/.config/lite-mcp/robot.token" >&2; exit 1; }
export MCP_AUTH_TOKEN
# MCP is on loopback: make sure no proxy is used for it
export NO_PROXY="localhost,127.0.0.1,::1,.local${NO_PROXY:+,$NO_PROXY}" no_proxy="localhost,127.0.0.1,::1,.local${no_proxy:+,$no_proxy}"
exec codex "$@"
