"""Gazebo 작업대와 오프라인 분석이 공유하는 Panda 시작 자세, 치수와 목표 구역. 단위는 rad, m, N."""

HOME = {f"panda_joint{i}": q for i, q in enumerate((0.0, -0.785, 0.0, -2.356, 0.0, 1.571, 0.785), start=1)}
BLOCK = (0.5, 0.15, 0.025)  # 블록의 처음 자리. cell.sdf 와 같다
GOAL = (0.5, -0.15)
GOAL_HALF = 0.06
PAD = 0.1037  # panda_hand 에서 손끝 가운데까지의 거리
GRASP_Z = BLOCK[2] + PAD
OPEN, CLOSED = 0.038, 0.0  # 손가락 하나의 위치
GRIP_FORCE = 20.0


def in_goal(block):
    """블록 중심이 목표 구역 안에 있고 바닥에 놓여 있는가."""
    return max(abs(block[0] - GOAL[0]), abs(block[1] - GOAL[1])) <= GOAL_HALF and abs(block[2] - BLOCK[2]) < 0.005
