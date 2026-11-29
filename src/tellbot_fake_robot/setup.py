from setuptools import setup

package_name = 'tellbot_fake_robot'

setup(
    name=package_name,
    version='0.1.0',
    packages=[package_name],
    data_files=[
        # Marker file that lets ament_index (and `ros2 run`) find this package.
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='Tanay Baisware',
    maintainer_email='tanay@example.com',
    description='Pure-Python fake TurtleBot 4 (fake_tb4) and an ASCII top-down viewer.',
    license='Apache-2.0',
    entry_points={
        'console_scripts': [
            'fake_tb4 = tellbot_fake_robot.fake_tb4:main',
            'ascii_view = tellbot_fake_robot.ascii_view:main',
        ],
    },
)
