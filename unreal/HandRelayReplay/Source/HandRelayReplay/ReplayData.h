#pragma once

#include "ReplayTypes.h"

// CSV 파싱과 시간축 검사는 게임 월드 없이도 검증할 수 있다.
struct FReplayData
{
	TArray<FReplaySample> Samples;
	TArray<FTransform> PartPoses; // 한 시각마다 PartNames 순서의 월드 자세
	TArray<FReplayBlock> Blocks;
	TArray<FReplayStop> Stops;
	TArray<FReplayMark> Marks;

	inline static constexpr const TCHAR* PartNames[] = {
		TEXT("link1"), TEXT("link2"), TEXT("link3"), TEXT("link4"), TEXT("link5"),
		TEXT("link6"), TEXT("link7"), TEXT("hand"), TEXT("leftfinger"), TEXT("rightfinger")};

	bool Load(const FString& Folder, FString& Message);
	TOptional<bool> IsActiveAt(double Time) const;
};
