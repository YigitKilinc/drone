#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""telsiz köprüsü: ros2 launch mobile_bridge telsiz.launch.py [token:=GIZLI] [tls:=false]"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    ayar = os.path.join(get_package_share_directory('mobile_bridge'), 'config', 'telsiz.yaml')
    return LaunchDescription([
        DeclareLaunchArgument('token', default_value='', description='boş = rastgele'),
        DeclareLaunchArgument('tls', default_value='true', description='false = şifresiz ws://'),
        Node(package='mobile_bridge', executable='telsiz_koprusu', name='telsiz_koprusu',
             output='screen', parameters=[ayar, {'token': LaunchConfiguration('token'),
                                                 'tls': ParameterValue(LaunchConfiguration('tls'),
                                                                       value_type=bool)}]),
    ])
