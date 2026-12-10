#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""telsiz köprüsü: ros2 launch mobile_bridge telsiz.launch.py [token:=GIZLI] [tls:=false]
[ortak_token_modu:=izleyici|operator|kapali] [admin_token:=YONETICI_ANAHTARI]"""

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
        DeclareLaunchArgument('ortak_token_modu', default_value='izleyici',
                              description='ortak token: izleyici | operator (eski davranış) | kapali'),
        DeclareLaunchArgument('admin_token', default_value='', description='boş = her açılışta rastgele'),
        Node(package='mobile_bridge', executable='telsiz_koprusu', name='telsiz_koprusu',
             output='screen', parameters=[ayar, {'token': LaunchConfiguration('token'),
                                                 'ortak_token_modu': LaunchConfiguration('ortak_token_modu'),
                                                 'admin_token': LaunchConfiguration('admin_token'),
                                                 'tls': ParameterValue(LaunchConfiguration('tls'),
                                                                       value_type=bool)}]),
    ])
