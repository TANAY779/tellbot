# Source in tellbot terminals:  source ~/tellbot/src/tools/env.sh
# Gives a clean ROS 2 Jazzy environment with only this workspace on top.
# ~/.bashrc also sources other workspaces (ros2_ws, warehouse_ws, ...), which
# can shadow package names, and leaves DDS discovery on the subnet.
# This file does not change ~/.bashrc.
_tb_ws=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
unset AMENT_PREFIX_PATH CMAKE_PREFIX_PATH COLCON_PREFIX_PATH PYTHONPATH
source /opt/ros/jazzy/setup.bash
[[ -f $_tb_ws/install/setup.bash ]] && source "$_tb_ws/install/setup.bash"
export ROS_DOMAIN_ID=17                          # keep this project's nodes off domain 0
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST   # Jazzy: only talk to nodes on this machine
# Keep API keys out of this terminal's environment: colcon writes the whole environment
# into build/*/colcon_command_prefix_*.sh.env and log/*/events.log, and every ROS process
# started here would inherit them. llm_agent and llm_smoke.py read ~/tellbot/.env themselves.
unset GEMINI_API_KEY OPENROUTER_API_KEY
echo "tellbot env: $_tb_ws, ROS_DOMAIN_ID=$ROS_DOMAIN_ID, discovery=$ROS_AUTOMATIC_DISCOVERY_RANGE"
unset _tb_ws
