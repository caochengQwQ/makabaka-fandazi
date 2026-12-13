set +u
source /home/caochengqwq/Projects/Hackson/lite_hackthon_repo-main/tools/env.sh >/dev/null
set +u
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
# 真机栈用赛方分配的组域：group-3 → ROS_DOMAIN_ID=13（与仓库 tools/domain.env 一致）。
# 2026-12-12 起由 92 改回 13。
export ROS_DOMAIN_ID=13
IFS= read -r MCP_AUTH_TOKEN < "$HOME/.config/lite-mcp/robot.token" || return 1
export MCP_AUTH_TOKEN
