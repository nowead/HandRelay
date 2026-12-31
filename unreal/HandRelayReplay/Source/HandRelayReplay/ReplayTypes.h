#pragma once

#include "CoreMinimal.h"

// ROS 좌표(m, 오른손, y 왼쪽)를 Unreal 좌표(cm, 왼손, Y 오른쪽)로 바꾼다. 변환은 이 두 함수에서만 한다.
inline FVector RosToUnreal(const FVector& Ros)
{
	return FVector(Ros.X, -Ros.Y, Ros.Z) * 100.0;
}

// y 를 뒤집은 공간에서는 y 축 둘레의 회전만 방향이 그대로이고, x 와 z 축 둘레의 회전은 반대가 된다.
inline FQuat RosToUnreal(const FQuat& Ros)
{
	return FQuat(-Ros.X, Ros.Y, -Ros.Z, Ros.W);
}

// states.csv 의 한 줄. 위치는 ROS 값 그대로다 (m, 오른손 좌표계).
struct FReplaySample
{
	double T;
	FVector Ros;
};

// block.csv 의 한 줄. Unreal 좌표다.
struct FReplayBlock
{
	double T;
	FTransform Pose;
};

// stops.csv 의 한 줄. 시각은 모두 기록의 t 다.
struct FReplayStop
{
	double LastInput;
	double Requested;
	TOptional<double> Stopped; // 빈 칸과 0초 정지를 구분한다.
	FString Reason;
};

// 시간축의 표시 하나
enum class EReplayMark : uint8
{
	Resume,
	LastInput,
	StopRequest,
	Stopped,
	Grasp,
	Release,
};

struct FReplayMark
{
	double T;
	EReplayMark Type;
};
