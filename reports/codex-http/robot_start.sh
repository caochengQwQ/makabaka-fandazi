#!/bin/bash
# Start the robot gateway on HTTPS 192.168.101.212:8788 and :8789 (same code, shared one-task lock).
# 8788 used to be the text-only API (server.py lan); that one is retired — do not run start.sh's lan mode.
set -eu
cd "$(dirname "$0")"
umask 077
for port in 8788 8789; do
  pidf=robot-$port.pid
  if test -e "$pidf" && kill -0 "$(cat "$pidf")" 2>/dev/null; then echo "$port already running: $(cat "$pidf")"; continue; fi
  ROBOT_GATEWAY_PORT=$port setsid env --default-signal=INT,QUIT nohup python3 -Bu robot_server.py lan >>robot.log 2>&1 </dev/null &
  echo "$!" >"$pidf"
  echo "$port started $(cat "$pidf")"
done
