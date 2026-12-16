#include "ReplayGameMode.h"

#include "Components/InputComponent.h"
#include "Engine/World.h"
#include "GameFramework/DefaultPawn.h"
#include "GameFramework/FloatingPawnMovement.h"
#include "GameFramework/PlayerController.h"
#include "ReplayArm.h"
#include "ReplayHUD.h"

AReplayGameMode::AReplayGameMode()
{
	HUDClass = AReplayHUD::StaticClass();
}

void AReplayGameMode::BeginPlay()
{
	Super::BeginPlay();
	AReplayArm* Arm = GetWorld()->SpawnActor<AReplayArm>();
	GetWorld()->GetFirstPlayerController()->GetHUD<AReplayHUD>()->Arm = Arm;
}

void AReplayGameMode::RestartPlayer(AController* NewPlayer)
{
	Super::RestartPlayer(NewPlayer);

	// 로봇은 원점에서 +X 를 본다. 로봇의 왼쪽 앞에서 팔과 작업대를 함께 본다.
	const FVector Camera(115.0, -75.0, 75.0);
	const FVector Target(27.0, 0.0, 28.0);
	APlayerController* Player = Cast<APlayerController>(NewPlayer);
	if (APawn* Pawn = Player ? Player->GetPawn() : nullptr)
	{
		Pawn->SetActorLocation(Camera);
		Player->SetControlRotation((Target - Camera).Rotation());
		if (UFloatingPawnMovement* Movement = Cast<UFloatingPawnMovement>(Pawn->GetMovementComponent()))
		{
			Movement->MaxSpeed = 100.f; // 1 m/s. 기본값은 이 장면에 너무 빠르다
		}
		// 기본 카메라는 Space 로 올라간다. 재생 키로 쓰므로 여기서 먼저 받아 카메라에 닿지 않게 한다.
		Player->InputComponent->BindAxisKey(EKeys::SpaceBar);
	}
}
