#include "ReplayArm.h"

#include "Algo/BinarySearch.h"
#include "Components/StaticMeshComponent.h"
#include "DrawDebugHelpers.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "GameFramework/PlayerController.h"
#include "HAL/FileManager.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Misc/CommandLine.h"
#include "Misc/Parse.h"
#include "Misc/Paths.h"
#include "UObject/ConstructorHelpers.h"

DEFINE_LOG_CATEGORY_STATIC(LogReplay, Log, All);

namespace
{
	// T 까지 온 마지막 줄
	template <typename RowType>
	int32 RowAt(const TArray<RowType>& Rows, double T)
	{
		return FMath::Max(0, Algo::UpperBoundBy(Rows, T, &RowType::T) - 1);
	}

	void SetColor(UStaticMeshComponent* Component, const FLinearColor& Color)
	{
		if (UMaterialInstanceDynamic* Material = Component->CreateDynamicMaterialInstance(0))
		{
			Material->SetVectorParameterValue(TEXT("Color"), Color);
		}
	}
}

AReplayArm::AReplayArm()
{
	PrimaryActorTick.bCanEverTick = true;
	RootComponent = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));

	auto AddMesh = [this](const TCHAR* Name, UStaticMesh* Mesh)
	{
		UStaticMeshComponent* Component = CreateDefaultSubobject<UStaticMeshComponent>(Name);
		Component->SetupAttachment(RootComponent);
		Component->SetStaticMesh(Mesh);
		Component->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		return Component;
	};

	static ConstructorHelpers::FObjectFinder<UMaterialInterface> Plain(TEXT("/Engine/BasicShapes/BasicShapeMaterial"));
	static ConstructorHelpers::FObjectFinder<UStaticMesh> Sphere(TEXT("/Engine/BasicShapes/Sphere"));
	static ConstructorHelpers::FObjectFinder<UStaticMesh> Cube(TEXT("/Engine/BasicShapes/Cube"));
	Ball = AddMesh(TEXT("Ball"), Sphere.Object);
	Ball->SetRelativeScale3D(FVector(0.03)); // 지름 3 cm

	// 블록과 목표 구역의 크기와 자리는 sim/cell.sdf 와 같다.
	Block = AddMesh(TEXT("Block"), Cube.Object);
	Goal = AddMesh(TEXT("Goal"), Cube.Object);
	Goal->SetRelativeLocation(RosToUnreal(FVector(0.5, -0.15, 0.0005)));
	Goal->SetRelativeScale3D(FVector(0.12, 0.12, 0.001));
	for (UStaticMeshComponent* Component : {Ball.Get(), Block.Get(), Goal.Get()})
	{
		Component->SetMaterial(0, Plain.Object);
	}

	auto FindPart = [](const FString& Name)
	{
		return ConstructorHelpers::FObjectFinder<UStaticMesh>(*(TEXT("/Game/Panda/") + Name)).Object;
	};
	Base = AddMesh(TEXT("link0"), FindPart(TEXT("link0")));
	for (const FString Name : FReplayData::PartNames)
	{
		Parts.Add(AddMesh(*Name, FindPart(Name.EndsWith(TEXT("finger")) ? TEXT("finger") : *Name)));
	}
}

void AReplayArm::BeginPlay()
{
	Super::BeginPlay();
	SetColor(Ball, FLinearColor(1.f, 0.35f, 0.f));
	SetColor(Block, FLinearColor(0.8f, 0.35f, 0.02f));
	SetColor(Goal, FLinearColor(0.05f, 0.5f, 0.1f));
	FindRecords();
	if (Records.Num() > 0)
	{
		Play(0);
		int32 StartMs;
		if (FParse::Value(FCommandLine::Get(), TEXT("ReplayAtMs="), StartMs))
		{
			Seek(StartMs / 1000.0);
		}
	}
}

void AReplayArm::FindRecords()
{
	const FString Demo = FPaths::ProjectDir() / TEXT("../../examples/replay");
	if (FParse::Param(FCommandLine::Get(), TEXT("ReplayDemo")))
	{
		RecordsDir = Demo;
	}
	else if (RecordsDir.IsEmpty())
	{
		RecordsDir = FPaths::ProjectDir() / TEXT("../../records");
		if (!FPaths::DirectoryExists(RecordsDir) && FPaths::DirectoryExists(Demo))
		{
			RecordsDir = Demo;
		}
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
		Message = FString::Printf(TEXT("%s 에 기록이 없습니다.\nConfig/UserGame.ini 에 RecordsDir=\"//서버/경로\" 를 따옴표까지 적으세요."), *RecordsDir);
	}
}

void AReplayArm::Play(int32 RecordIndex)
{
	Record = RecordIndex;
	Index = 0;
	PlayTime = 0.0;
	bPlaying = bJustLoaded = false;
	FlushPersistentDebugLines(GetWorld());
	const bool bLoaded = Data.Load(RecordsDir / Records[Record], Message);
	const bool bHasArm = !Data.PartPoses.IsEmpty();
	Base->SetVisibility(bHasArm);
	Ball->SetVisibility(bLoaded && !bHasArm);
	for (UStaticMeshComponent* Part : Parts)
	{
		Part->SetVisibility(bHasArm);
	}
	Block->SetVisibility(!Data.Blocks.IsEmpty());
	UE_LOG(LogReplay, Display, TEXT("%s: %d states, %d part poses, %d block poses, %d marks"), *Records[Record], Data.Samples.Num(),
	       Data.PartPoses.Num(), Data.Blocks.Num(), Data.Marks.Num());
	if (!bLoaded)
	{
		return;
	}

	// 로봇 바닥(원점)의 Unreal 축. 빨강 X 앞, 초록 Y 오른쪽, 파랑 Z 위
	DrawDebugLine(GetWorld(), FVector::ZeroVector, FVector(20, 0, 0), FColor::Red, true, -1.f, 0, 0.5f);
	DrawDebugLine(GetWorld(), FVector::ZeroVector, FVector(0, 20, 0), FColor::Green, true, -1.f, 0, 0.5f);
	DrawDebugLine(GetWorld(), FVector::ZeroVector, FVector(0, 0, 20), FColor::Blue, true, -1.f, 0, 0.5f);
	// 집게가 지나간 길 전체. 3 mm 보다 적게 움직인 줄은 합친다
	FVector From = RosToUnreal(Data.Samples[0].Ros);
	for (const FReplaySample& Sample : Data.Samples)
	{
		const FVector To = RosToUnreal(Sample.Ros);
		if (FVector::Dist(From, To) > 0.3)
		{
			DrawDebugLine(GetWorld(), From, To, FColor::Orange, true, -1.f, 0, 0.2f);
			From = To;
		}
	}

	PlayTime = Data.Samples[0].T;
	bPlaying = bJustLoaded = true;
	ShowPose();
}

void AReplayArm::Seek(double T)
{
	if (Data.Samples.Num() > 0)
	{
		PlayTime = FMath::Clamp(T, Data.Samples[0].T, Data.Samples.Last().T);
		bPlaying = false;
		StartedAt = 0.0;
		ShowPose();
	}
}

void AReplayArm::HandleKeys()
{
	const APlayerController* Player = GetWorld()->GetFirstPlayerController();
	if (!Player || Records.IsEmpty())
	{
		return;
	}
	if (Player->WasInputKeyJustPressed(EKeys::N))
	{
		Play((Record + 1) % Records.Num());
	}
	else if (Player->WasInputKeyJustPressed(EKeys::R))
	{
		Play(Record);
	}
	else if (Data.Samples.IsEmpty())
	{
		return;
	}
	else if (Player->WasInputKeyJustPressed(EKeys::SpaceBar))
	{
		if (PlayTime >= Data.Samples.Last().T)
		{
			Seek(Data.Samples[0].T);
		}
		bPlaying = !bPlaying;
		StartedAt = 0.0;
	}
	else if (Player->WasInputKeyJustPressed(EKeys::Right))
	{
		if (const FReplayMark* Next = Data.Marks.FindByPredicate([this](const FReplayMark& Mark) { return Mark.T > PlayTime; }))
		{
			Seek(Next->T);
		}
	}
	else if (Player->WasInputKeyJustPressed(EKeys::Left))
	{
		const int32 Previous = Data.Marks.FindLastByPredicate([this](const FReplayMark& Mark) { return Mark.T < PlayTime; });
		if (Previous != INDEX_NONE)
		{
			Seek(Data.Marks[Previous].T);
		}
	}
}

void AReplayArm::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	HandleKeys();
	if (!bPlaying)
	{
		return;
	}
	if (bJustLoaded)
	{
		// 파일을 읽느라 걸린 시간이 재생 시간에 섞이지 않게 다음 프레임부터 센다.
		bJustLoaded = false;
		StartedAt = FPlatformTime::Seconds();
		return;
	}
	PlayTime += DeltaSeconds * Speed;
	if (PlayTime >= Data.Samples.Last().T)
	{
		PlayTime = Data.Samples.Last().T;
		bPlaying = false;
		if (StartedAt > 0.0)
		{
			UE_LOG(LogReplay, Display, TEXT("%s: record %.2f s, played %.2f s"), *Records[Record], Data.Samples.Last().T - Data.Samples[0].T,
			       FPlatformTime::Seconds() - StartedAt);
		}
	}
	ShowPose();
}

void AReplayArm::ShowPose()
{
	Index = RowAt(Data.Samples, PlayTime); // 기록은 100 Hz 라 보간 없이도 매끄럽다
	Ball->SetRelativeLocation(RosToUnreal(Data.Samples[Index].Ros));
	if (Data.PartPoses.Num() > 0)
	{
		for (int32 Part = 0; Part < Parts.Num(); ++Part)
		{
			Parts[Part]->SetRelativeTransform(Data.PartPoses[Index * Parts.Num() + Part]);
		}
	}
	if (Data.Blocks.Num() > 0)
	{
		Block->SetRelativeTransform(Data.Blocks[RowAt(Data.Blocks, PlayTime)].Pose);
	}
}
