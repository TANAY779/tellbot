from glob import glob

from setuptools import setup

package_name = 'tellbot_agent'

setup(
    name=package_name,
    version='0.1.0',
    packages=[package_name, package_name + '.llm'],
    data_files=[
        # Marker file that lets ament_index (and `ros2 run`) find this package.
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        ('share/' + package_name + '/prompts', glob('prompts/*.j2')),
        ('share/' + package_name + '/mock', glob('mock/*.yaml')),
    ],
    # openai and pydantic v2 come from `pip install --user` (src/tools/requirements.txt),
    # not rosdep: apt's python3-pydantic is v1.
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='Tanay Baisware',
    maintainer_email='tanay@example.com',
    description='llm_agent: the LLM tool loop, LLM clients, prompt, traces and the ask CLI.',
    license='Apache-2.0',
    entry_points={
        'console_scripts': [
            'llm_agent = tellbot_agent.agent_node:main',
            'ask = tellbot_agent.cli:entry',
        ],
    },
)
