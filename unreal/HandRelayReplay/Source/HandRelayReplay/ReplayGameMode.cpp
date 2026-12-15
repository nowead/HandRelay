#include "ReplayGameMode.h"

#include "Engine/World.h"
#include "GameFramework/Controller.h"
#include "GameFramework/DefaultPawn.h"
#include "GameFramework/FloatingPawnMovement.h"
#include "ReplayPoint.h"

void AReplayGameMode::BeginPlay()
{
	Super::BeginPlay();
	GetWorld()->SpawnActor<AReplayPoint>();
}

void AReplayGameMode::RestartPlayer(AController* NewPlayer)
{
	Super::RestartPlayer(NewPlayer);

	// 로봇은 원점에서 +X 를 본다. 로봇의 뒤쪽 위에서 집게가 움직이는 곳을 내려다본다.
	const FVector Camera(-40.0, 45.0, 85.0);
	const FVector Target(25.0, 0.0, 42.0);
	if (APawn* Pawn = NewPlayer ? NewPlayer->GetPawn() : nullptr)
	{
		Pawn->SetActorLocation(Camera);
		NewPlayer->SetControlRotation((Target - Camera).Rotation());
		if (UFloatingPawnMovement* Movement = Cast<UFloatingPawnMovement>(Pawn->GetMovementComponent()))
		{
			Movement->MaxSpeed = 100.f; // 1 m/s. 기본값은 이 장면에 너무 빠르다
		}
	}
}
