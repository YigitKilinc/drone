import os
from glob import glob

from setuptools import find_packages, setup

package_name = 'mobile_bridge'

setup(
    name=package_name,
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        (os.path.join('share', package_name, 'launch'), glob('launch/*.launch.py')),
        (os.path.join('share', package_name, 'config'), glob('config/*.yaml')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='lenovo',
    maintainer_email='lenovo@todo.todo',
    description='Telefon telsiz uygulamasi icin WebSocket koprusu',
    license='Apache-2.0',
    entry_points={
        'console_scripts': [
            'telsiz_koprusu = mobile_bridge.kopru_node:main',
        ],
    },
)
