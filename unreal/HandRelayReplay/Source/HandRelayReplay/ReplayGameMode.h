#pragma once

#include "CoreMinimal.h"
#include "GameFramework/GameModeBase.h"
#include "ReplayGameMode.generated.h"

// 빈 맵에서 Play 를 누르면 재생할 점을 만들고, 로봇 뒤에서 바라보게 카메라를 둔다.
UCLASS()
class AReplayGameMode : public AGameModeBase
{
	GENERATED_BODY()

public:
	virtual void BeginPlay() override;
	virtual void RestartPlayer(AController* NewPlayer) override;
};
