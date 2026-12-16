# 공식 MoveIt 2 (ROS 2 Jazzy) 이미지에 Gazebo 를 더한다.
FROM moveit/moveit2:jazzy-release
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ros-jazzy-ros-gz-sim ros-jazzy-ros-gz-bridge ros-jazzy-gz-ros2-control \
 && rm -rf /var/lib/apt/lists/*
