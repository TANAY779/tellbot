"""Bring up tellbot: the robot backend, skill_server and llm_agent (plan section 4.3).

    ros2 launch tellbot_bringup bringup.launch.py                   # fake robot, mock LLM
    ros2 launch tellbot_bringup bringup.launch.py llm_mode:=live    # Gemini; uses quota
    ros2 launch tellbot_bringup bringup.launch.py --show-args

Then, in another terminal:  ros2 run tellbot_agent ask "go to the kitchen"

Arguments
  backend   fake: the pure-Python fake TurtleBot 4 (Phases 1-7). loopback, gazebo and
            robot arrive in later phases; the rest of the system does not change.
  llm_mode  mock: scripted replies, no network. live: the first model in llm.yaml.
            (replay arrives in Phase 2.)
  env_file  KEY=VALUE file with API keys for live mode. Shell variables win. The key is
            read by llm_agent itself; it never becomes a ROS parameter.

All nodes run on wall time in Phase 1 (no /clock).
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

BACKENDS = ('fake',)
LLM_MODES = ('mock', 'live')


def _nodes(context):
    """Build the node list once the argument values are known.

    An OpaqueFunction runs at launch time with the resolved arguments, so plain Python
    can check them and fail with a clear message instead of starting a half-working system.
    """
    backend = LaunchConfiguration('backend').perform(context)
    llm_mode = LaunchConfiguration('llm_mode').perform(context)
    env_file = LaunchConfiguration('env_file').perform(context)
    if backend not in BACKENDS:
        raise RuntimeError(f"backend:={backend} is not available yet; Phase 1 supports "
                           f"{', '.join(BACKENDS)}")
    if llm_mode not in LLM_MODES:
        raise RuntimeError(f"llm_mode:={llm_mode} is not available yet; use "
                           f"{' or '.join(LLM_MODES)}")

    config = os.path.join(get_package_share_directory('tellbot_bringup'), 'config')
    params = os.path.join(config, 'params.yaml')
    nodes = []
    if backend == 'fake':
        nodes.append(Node(package='tellbot_fake_robot', executable='fake_tb4', name='fake_tb4',
                          output='screen', parameters=[params]))
    nodes.append(Node(
        package='tellbot_skills', executable='skill_server', name='skill_server',
        output='screen',
        parameters=[params, {'world_file': os.path.join(config, 'world_depot.yaml'),
                             'rules_file': os.path.join(config, 'rules.yaml')}]))
    nodes.append(Node(
        package='tellbot_agent', executable='llm_agent', name='llm_agent', output='screen',
        parameters=[params, {'llm.mode': llm_mode,
                             'llm.config_file': os.path.join(config, 'llm.yaml'),
                             'env_file': env_file}]))
    return nodes


def generate_launch_description() -> LaunchDescription:
    return LaunchDescription([
        DeclareLaunchArgument('backend', default_value='fake',
                              description=f"Robot backend: {' | '.join(BACKENDS)}"),
        DeclareLaunchArgument('llm_mode', default_value='mock',
                              description=f"LLM: {' | '.join(LLM_MODES)}"),
        DeclareLaunchArgument('env_file', default_value=os.path.expanduser('~/tellbot/.env'),
                              description='File with API keys for llm_mode:=live'),
        OpaqueFunction(function=_nodes),
    ])
