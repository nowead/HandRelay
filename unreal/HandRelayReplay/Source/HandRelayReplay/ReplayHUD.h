#pragma once

#include "CoreMinimal.h"
#include "GameFramework/HUD.h"
#include "ReplayHUD.generated.h"

class AReplayArm;

// 왼쪽 위의 정보 글자와 아래의 시간축. 시간축을 누르면 그 시각으로 간다.
UCLASS()
class AReplayHUD : public AHUD
{
	GENERATED_BODY()

public:
	virtual void BeginPlay() override;
	virtual void DrawHUD() override;

	UPROPERTY()
	TObjectPtr<AReplayArm> Arm;

private:
	void DrawInfo();
	void DrawTimeline();
	// 글자를 그리고 그 너비를 돌려준다.
	float Write(const FString& Text, float X, float Y, const FLinearColor& Color = FLinearColor::White);

	float Scale = 1.f; // 화면 높이 720 을 1 로 본 크기
	bool bDragging = false;
};
