cmake_minimum_required(VERSION 3.8)
project(tellbot_interfaces)

# Interface packages must be ament_cmake: rosidl generates C, C++ and Python code
# from the .action/.srv files, and that generator runs through CMake.
find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)

rosidl_generate_interfaces(${PROJECT_NAME}
  "action/ExecuteCommand.action"
  "action/ExecuteSkill.action"
  "srv/DescribeSkills.srv"
)

ament_export_dependencies(rosidl_default_runtime)
ament_package()
