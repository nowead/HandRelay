# 공식 MoveIt 2 (ROS 2 Jazzy) 이미지에 Gazebo 와 이 프로젝트의 메시지(handrelay_msgs)를 더한다.
FROM moveit/moveit2:jazzy-release
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ros-jazzy-ros-gz-sim ros-jazzy-ros-gz-bridge ros-jazzy-gz-ros2-control \
 && rm -rf /var/lib/apt/lists/*
COPY handrelay_msgs /opt/handrelay/src/handrelay_msgs
RUN . /opt/ros/jazzy/setup.sh \
 && cd /opt/handrelay \
 && colcon build --merge-install \
 && sed -i 's|^exec|source /opt/handrelay/install/setup.bash --\nexec|' /ros_entrypoint.sh
