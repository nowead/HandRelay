#include "ReplayPoint.h"

#include "Components/StaticMeshComponent.h"
#include "DrawDebugHelpers.h"
#include "Engine/Engine.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "GameFramework/PlayerController.h"
#include "HAL/FileManager.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "UObject/ConstructorHelpers.h"

DEFINE_LOG_CATEGORY_STATIC(LogReplay, Log, All);

FVector AReplayPoint::RosToUnreal(const FVector& Ros)
{
	return FVector(Ros.X, -Ros.Y, Ros.Z) * 100.0;
}

AReplayPoint::AReplayPoint()
{
	PrimaryActorTick.bCanEverTick = true;

	Ball = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("Ball"));
	RootComponent = Ball;
	static ConstructorHelpers::FObjectFinder<UStaticMesh> Sphere(TEXT("/Engine/BasicShapes/Sphere"));
	static ConstructorHelpers::FObjectFinder<UMaterialInterface> Material(TEXT("/Engine/BasicShapes/BasicShapeMaterial"));
	Ball->SetStaticMesh(Sphere.Object);
	Ball->SetMaterial(0, Material.Object);
	Ball->SetWorldScale3D(FVector(0.03)); // 지름 3 cm
	Ball->SetCollisionEnabled(ECollisionEnabled::NoCollision);
}

void AReplayPoint::BeginPlay()
{
	Super::BeginPlay();
	if (UMaterialInstanceDynamic* Material = Ball->CreateDynamicMaterialInstance(0))
	{
		Material->SetVectorParameterValue(TEXT("Color"), FLinearColor(1.f, 0.35f, 0.f));
	}
	FindRecords();
	if (Records.Num() > 0)
	{
		Play(0);
	}
}

void AReplayPoint::FindRecords()
{
	if (RecordsDir.IsEmpty())
	{
		RecordsDir = FPaths::ProjectDir() / TEXT("../../records");
	}
	IFileManager& Files = IFileManager::Get();
	TArray<FString> Names;
	Files.FindFiles(Names, *(RecordsDir / TEXT("*")), false, true);

	TMap<FString, FDateTime> Times;
	for (const FString& Name : Names)
	{
		const FString File = RecordsDir / Name / TEXT("states.csv");
		if (Files.FileExists(*File))
		{
			Times.Add(Name, Files.GetTimeStamp(*File));
		}
	}
	Times.ValueSort([](const FDateTime& A, const FDateTime& B) { return A > B; });
	Times.GetKeys(Records);

	UE_LOG(LogReplay, Display, TEXT("%s: %d records"), *RecordsDir, Records.Num());
	if (Records.IsEmpty())
	{
		Message = FString::Printf(TEXT("No records in %s\nSet RecordsDir=\"//server/path\" (with quotes) in Config/UserGame.ini"), *RecordsDir);
	}
}

void AReplayPoint::Play(int32 RecordIndex)
{
	Record = RecordIndex;
	Samples.Reset();
	Index = 0;
	bPlaying = false;
	Message.Reset();

	TArray<FString> Lines;
	FFileHelper::LoadFileToStringArray(Lines, *(RecordsDir / Records[Record] / TEXT("states.csv")));

	// 첫 줄은 열 이름: stamp, t, x, y, z, qx, ...
	TArray<FString> Cells;
	for (int32 Line = 1; Line < Lines.Num(); ++Line)
	{
		if (Lines[Line].ParseIntoArray(Cells, TEXT(","), false) >= 5)
		{
			Samples.Add({FCString::Atod(*Cells[1]),
			             FVector(FCString::Atod(*Cells[2]), FCString::Atod(*Cells[3]), FCString::Atod(*Cells[4]))});
		}
	}
	if (Samples.IsEmpty())
	{
		Message = FString::Printf(TEXT("%s: states.csv is empty"), *Records[Record]);
		return;
	}

	FlushPersistentDebugLines(GetWorld());
	// 로봇 바닥(원점)의 Unreal 축. 빨강 X 앞, 초록 Y 오른쪽, 파랑 Z 위
	DrawDebugLine(GetWorld(), FVector::ZeroVector, FVector(20, 0, 0), FColor::Red, true, -1.f, 0, 0.5f);
	DrawDebugLine(GetWorld(), FVector::ZeroVector, FVector(0, 20, 0), FColor::Green, true, -1.f, 0, 0.5f);
	DrawDebugLine(GetWorld(), FVector::ZeroVector, FVector(0, 0, 20), FColor::Blue, true, -1.f, 0, 0.5f);
	SetActorLocation(RosToUnreal(Samples[0].Ros));
}

void AReplayPoint::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);

	if (const APlayerController* Player = GetWorld()->GetFirstPlayerController(); Player && Records.Num() > 0)
	{
		if (Player->WasInputKeyJustPressed(EKeys::N))
		{
			Play((Record + 1) % Records.Num());
		}
		else if (Player->WasInputKeyJustPressed(EKeys::R))
		{
			Play(Record);
		}
	}

	if (Samples.Num() > 0 && Index == 0 && !bPlaying)
	{
		// 파일을 읽느라 걸린 시간이 재생 시간에 섞이지 않게 다음 프레임부터 센다.
		bPlaying = true;
		PlayTime = Samples[0].T;
		StartedAt = FPlatformTime::Seconds();
	}
	else if (bPlaying)
	{
		PlayTime += DeltaSeconds * Speed;
		while (Index + 1 < Samples.Num() && Samples[Index + 1].T <= PlayTime)
		{
			++Index;
			DrawDebugLine(GetWorld(), RosToUnreal(Samples[Index - 1].Ros), RosToUnreal(Samples[Index].Ros),
			              FColor::Orange, true, -1.f, 0, 0.3f);
		}
		SetActorLocation(RosToUnreal(Samples[Index].Ros)); // 기록은 100 Hz 라 보간 없이도 매끄럽다

		if (Index == Samples.Num() - 1)
		{
			bPlaying = false;
			const FVector RosMove = Samples.Last().Ros - Samples[0].Ros;
			const FVector UnrealMove = GetActorLocation() - RosToUnreal(Samples[0].Ros);
			UE_LOG(LogReplay, Display, TEXT("%s: record %.2f s, played %.2f s, ROS move (%s) m, Unreal move (%s) cm"),
			       *Records[Record], Samples.Last().T - Samples[0].T, FPlatformTime::Seconds() - StartedAt,
			       *RosMove.ToString(), *UnrealMove.ToString());
		}
	}
	ShowStatus();
}

void AReplayPoint::ShowStatus() const
{
	FString Text = Message;
	if (Samples.Num() > 0)
	{
		const FVector Ros = Samples[Index].Ros;
		const FVector Move = Ros - Samples[0].Ros;
		const FVector Here = GetActorLocation();
		const FVector HereMove = Here - RosToUnreal(Samples[0].Ros);
		Text = FString::Printf(
			TEXT("%s  (%d/%d)%s\n")
			TEXT("time    %6.2f / %.2f s\n")
			TEXT("ROS     x %+.3f  y %+.3f  z %+.3f m    moved %+.3f %+.3f %+.3f\n")
			TEXT("Unreal  X %+.1f  Y %+.1f  Z %+.1f cm    moved %+.1f %+.1f %+.1f\n")
			TEXT("N: next record   R: restart   axes: red X front, green Y right, blue Z up"),
			*Records[Record], Record + 1, Records.Num(), bPlaying ? TEXT("") : TEXT("  END"),
			Samples[Index].T - Samples[0].T, Samples.Last().T - Samples[0].T,
			Ros.X, Ros.Y, Ros.Z, Move.X, Move.Y, Move.Z,
			Here.X, Here.Y, Here.Z, HereMove.X, HereMove.Y, HereMove.Z);
	}
	GEngine->AddOnScreenDebugMessage(1, 1.f, FColor::White, Text, true, FVector2D(1.3f));
}
