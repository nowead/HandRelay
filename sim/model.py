"""MoveIt 의 Panda 모델에 물리 시뮬레이션에 필요한 것만 더해 URDF 문자열로 돌려준다.

더하는 것: 링크마다 질량과 관성, 손가락 충돌 상자, Gazebo 로 바꾼 ros2_control 하드웨어, 손가락 마찰.
질량과 관성, 손가락 상자의 크기는 제조사가 공개한 모델에서 가져왔다.
  https://github.com/frankarobotics/franka_description (Apache-2.0): robots/fer, end_effectors/franka_hand
"""
import math
import xml.etree.ElementTree as ET

import xacro
from ament_index_python.packages import get_package_share_directory

# 링크: (질량 kg, 질량중심 m, 관성 ixx ixy ixz iyy iyz izz kg·m²)
INERTIALS = {
    "panda_link0": (2.3966, (-0.0172, 0.0004, 0.0745), (0.009, 0.0, 0.002, 0.0115, 0.0, 0.0085)),
    "panda_link1": (2.7907, (0.00033, -0.02204, -0.04762), (0.01564782655, 5.31236e-06, -3.676721e-05, 0.01439883526, -0.00248480843, 0.00500443991)),
    "panda_link2": (2.542, (0.00038, -0.09211, 0.01908), (0.01662427728, 3.086077e-05, 8.3594e-06, 0.00462501261, 0.0035589983, 0.01545124526)),
    "panda_link3": (2.2513, (0.05152, 0.01696, -0.02971), (0.00631741992, 0.00097309955, 0.00292525834, 0.00866285493, 0.00093469224, 0.00657804051)),
    "panda_link4": (2.2037, (-0.05113, 0.05825, 0.01698), (0.00784585566, -0.00339591957, 0.00158704074, 0.00649543136, -0.00181477884, 0.01003079917)),
    "panda_link5": (2.2855, (-5e-05, 0.0373, -0.0928), (0.02297014781, -9.49345e-06, -2.063156e-05, 0.02095060919, 0.00382345782, 0.00430606551)),
    "panda_link6": (1.353, (0.06572, -0.00371, 0.00153), (0.00087964522, -0.00021487814, -0.00011911662, 0.00277796968, 1.274322e-05, 0.00286701969)),
    "panda_link7": (0.35973, (0.00089, -0.00044, 0.05491), (0.00019541063, 1.65231e-06, 1.48826e-06, 0.00019210361, -1.31132e-06, 0.00017936256)),
    "panda_hand": (0.6544, (-3.76e-05, 0.0119128, 0.020726), (0.00186, 0.0, 0.0, 0.0003, -2e-05, 0.00174)),
    "panda_leftfinger": (0.0291, (0.0, 0.015285, 0.0219675), (8.49e-06, 0.0, 0.0, 8.53e-06, -1.06e-06, 1.77e-06)),
    "panda_rightfinger": (0.0291, (0.0, -0.015285, 0.0219675), (8.49e-06, -0.0, 0.0, 8.53e-06, 1.06e-06, 1.77e-06)),
}

# 왼손가락의 충돌 상자: (크기, 위치, x축 회전). 오른손가락은 y 를 뒤집은 거울상이다.
# 원래의 그물(mesh) 모양은 접촉 계산이 불안정하다. 마지막 상자가 물체에 닿는 손끝이다.
FINGER_BOXES = [
    ((0.022, 0.015, 0.020), (0, 0.0185, 0.011), 0.0),
    ((0.022, 0.0088, 0.0038), (0, 0.0068, 0.0022), 0.0),
    ((0.0175, 0.007, 0.0235), (0, 0.0159, 0.02835), math.pi / 6),
    ((0.0175, 0.0152, 0.0185), (0, 0.00758, 0.04525), 0.0),
]
FINGER_FRICTION = 1.0
FINGER_OPEN = 0.035  # 시작할 때 손가락 하나가 벌어진 거리 (m)
# 오른손가락은 왼손가락을 따라 움직인다. 실제로는 모터 하나가 둘을 함께 움직이지만 여기서는 힘을 따로 낸다.
# 왼손가락(20 N)과 한계가 같으면 블록을 문 채 둘이 한쪽으로 밀려나므로, 더 크게 준다.
FOLLOWER_EFFORT = 60  # N


def numbers(values):
    return " ".join(str(v) for v in values)


def add_inertial(link):
    mass, center, inertia = INERTIALS[link.get("name")]
    inertial = ET.SubElement(link, "inertial")
    ET.SubElement(inertial, "origin", xyz=numbers(center), rpy="0 0 0")
    ET.SubElement(inertial, "mass", value=str(mass))
    ET.SubElement(inertial, "inertia", dict(zip(("ixx", "ixy", "ixz", "iyy", "iyz", "izz"), map(str, inertia))))


def replace_finger_collision(link, side):
    link.remove(link.find("collision"))
    for size, (x, y, z), roll in FINGER_BOXES:
        collision = ET.SubElement(link, "collision")
        ET.SubElement(collision, "origin", xyz=numbers((x, side * y, z)), rpy=numbers((side * roll, 0, 0)))
        ET.SubElement(ET.SubElement(collision, "geometry"), "box", size=numbers(size))


def panda_urdf(controllers_file):
    share = get_package_share_directory("moveit_resources_panda_moveit_config")
    robot = ET.fromstring(xacro.process_file(f"{share}/config/panda.urdf.xacro").toxml())

    links = {link.get("name"): link for link in robot.findall("link")}
    for name in INERTIALS:
        add_inertial(links[name])
    replace_finger_collision(links["panda_leftfinger"], 1)
    replace_finger_collision(links["panda_rightfinger"], -1)

    robot.find("joint[@name='panda_finger_joint2']/limit").set("effort", str(FOLLOWER_EFFORT))

    # 바닥에 고정한다.
    ET.SubElement(robot, "link", name="world")
    base = ET.SubElement(robot, "joint", name="world_joint", type="fixed")
    ET.SubElement(base, "parent", link="world")
    ET.SubElement(base, "child", link="panda_link0")

    for plugin in robot.findall("ros2_control/hardware/plugin"):
        plugin.text = "gz_ros2_control/GazeboSimSystem"
    for joint in robot.findall("ros2_control/joint"):
        if joint.get("name").startswith("panda_finger"):
            joint.find("state_interface[@name='position']/param").text = str(FINGER_OPEN)

    gazebo = ET.SubElement(robot, "gazebo")
    plugin = ET.SubElement(
        gazebo, "plugin", filename="gz_ros2_control-system", name="gz_ros2_control::GazeboSimROS2ControlPlugin"
    )
    ET.SubElement(plugin, "parameters").text = controllers_file
    for finger in ("panda_leftfinger", "panda_rightfinger"):
        surface = ET.SubElement(robot, "gazebo", reference=finger)
        ET.SubElement(surface, "mu1").text = str(FINGER_FRICTION)
        ET.SubElement(surface, "mu2").text = str(FINGER_FRICTION)
    return ET.tostring(robot, encoding="unicode")
