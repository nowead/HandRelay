#pragma once

#include "CoreMinimal.h"
#include "GameFramework/GameModeBase.h"
#include "ReplayGameMode.generated.h"

// 빈 맵에서 Play 를 누르면 재생할 팔을 만들고, 작업대가 보이게 카메라를 둔다.
UCLASS()
class AReplayGameMode : public AGameModeBase
{
	GENERATED_BODY()

public:
	AReplayGameMode();

	virtual void BeginPlay() override;
	virtual void RestartPlayer(AController* NewPlayer) override;
};
