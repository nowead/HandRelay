#include "ReplayGameMode.h"

#include "Camera/PlayerCameraManager.h"
#include "Engine/World.h"
#include "GameFramework/DefaultPawn.h"
#include "GameFramework/FloatingPawnMovement.h"
#include "GameFramework/PlayerController.h"
#include "ReplayArm.h"
#include "ReplayHUD.h"

void AReplayCamera::MoveUp_World(float Value)
{
	const APlayerController* Player = Cast<APlayerController>(GetController());
	if (!Player || !Player->IsInputKeyDown(EKeys::SpaceBar))
	{
		Super::MoveUp_World(Value);
	}
}

void AReplayCamera::TurnAtRate(float Rate)
{
	const APlayerController* Player = Cast<APlayerController>(GetController());
	if (!Player || !(Player->IsInputKeyDown(EKeys::Left) || Player->IsInputKeyDown(EKeys::Right)))
	{
		Super::TurnAtRate(Rate);
	}
}

AReplayGameMode::AReplayGameMode()
{
	DefaultPawnClass = AReplayCamera::StaticClass();
	HUDClass = AReplayHUD::StaticClass();
}

void AReplayGameMode::BeginPlay()
{
	Super::BeginPlay();
	AReplayArm* Arm = GetWorld()->SpawnActor<AReplayArm>();
	if (APlayerController* Player = GetWorld()->GetFirstPlayerController())
	{
		if (AReplayHUD* ReplayHUD = Player->GetHUD<AReplayHUD>())
		{
			ReplayHUD->Arm = Arm;
		}
	}
}

void AReplayGameMode::RestartPlayer(AController* NewPlayer)
{
	Super::RestartPlayer(NewPlayer);

	// 로봇은 원점에서 +X 를 본다. 로봇의 왼쪽 앞에서 팔과 작업대를 함께 본다.
	const FVector Camera(84.0, -95.0, 78.0);
	const FVector Target(28.0, 10.0, 28.0);
	APlayerController* Player = Cast<APlayerController>(NewPlayer);
	if (APawn* Pawn = Player ? Player->GetPawn() : nullptr)
	{
		Pawn->SetActorLocation(Camera);
		Player->SetControlRotation((Target - Camera).Rotation());
		if (UFloatingPawnMovement* Movement = Cast<UFloatingPawnMovement>(Pawn->GetMovementComponent()))
		{
			Movement->MaxSpeed = 100.f; // 1 m/s. 기본값은 이 장면에 너무 빠르다
		}
		if (Player->PlayerCameraManager)
		{
			Player->PlayerCameraManager->SetFOV(73.f);
		}
	}
}
