from setuptools import setup

package_name = 'tellbot_skills'

setup(
    name=package_name,
    version='0.1.0',
    packages=[package_name],
    data_files=[
        # Marker file that lets ament_index (and `ros2 run`) find this package.
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
    ],
    # pydantic v2 comes from `pip install --user` (src/tools/requirements.txt), not rosdep:
    # apt's python3-pydantic is v1.
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='Tanay Baisware',
    maintainer_email='tanay@example.com',
    description='skill_server: skill registry, world model, grounder and validator.',
    license='Apache-2.0',
    entry_points={
        'console_scripts': [
            'skill_server = tellbot_skills.skill_server:main',
        ],
    },
)
