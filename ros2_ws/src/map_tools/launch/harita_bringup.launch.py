#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""harita_bringup.launch.py: harita_node + mission_executor (+ istenirse places_node)"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    ayar = os.path.join(get_package_share_directory('map_tools'), 'config', 'harita.yaml')
    saglayici = LaunchConfiguration('saglayici')

    return LaunchDescription([
        DeclareLaunchArgument('saglayici', default_value='osm',
                              description='yerel | osm | google | yerel,osm'),
        DeclareLaunchArgument('places', default_value='false',
                              description='/map/find_nearest servisini de başlat'),
        Node(package='map_tools', executable='harita_node', name='harita_node', output='screen',
             parameters=[ayar, {'saglayici': saglayici}]),
        Node(package='map_tools', executable='places_node', name='places_node', output='screen',
             parameters=[ayar, {'saglayici': saglayici}],
             condition=IfCondition(LaunchConfiguration('places'))),
        Node(package='mission_executor', executable='executor', name='mission_executor',
             output='screen', remappings=[('/drone/command', '/drone/command_harita')]),
    ])
