#pragma once

#include "CoreMinimal.h"
#include "GameFramework/DefaultPawn.h"
#include "GameFramework/GameModeBase.h"
#include "ReplayGameMode.generated.h"

// 기본 Pawn의 Space와 방향키 이동이 재생 조작과 겹치지 않게 한다.
UCLASS()
class AReplayCamera : public ADefaultPawn
{
	GENERATED_BODY()

public:
	virtual void MoveUp_World(float Value) override;
	virtual void TurnAtRate(float Rate) override;
};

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
