#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""görev 1.6: tüm sistemi tek seferde başlatan launch"""

import os
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    start_agent_arg = DeclareLaunchArgument(
        'start_agent',
        default_value='false',
        description='MicroXRCEAgent köprüsünü launch içinden başlat (port 8888)'
    )

    start_agent = LaunchConfiguration('start_agent')

    # 1. MicroXRCEAgent süreci
    home_dir = os.path.expanduser('~')
    agent_bin = os.path.join(home_dir, '.local', 'bin', 'MicroXRCEAgent')
    local_lib = os.path.join(home_dir, '.local', 'lib')
    curr_ld = os.environ.get('LD_LIBRARY_PATH', '')

    micro_xrce_agent = ExecuteProcess(
        condition=IfCondition(start_agent),
        cmd=['env', f'LD_LIBRARY_PATH={local_lib}:{curr_ld}', agent_bin, 'udp4', '-p', '8888'],
        name='micro_xrce_agent',
        output='screen'
    )

    # 2. mission executor düğümü
    executor_node = Node(
        package='mission_executor',
        executable='executor',
        name='mission_executor',
        output='screen'
    )

    return LaunchDescription([
        start_agent_arg,
        micro_xrce_agent,
        executor_node,
    ])

