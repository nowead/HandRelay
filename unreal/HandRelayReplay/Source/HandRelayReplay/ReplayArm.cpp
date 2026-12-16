#include "ReplayArm.h"

#include "Algo/BinarySearch.h"
#include "Components/StaticMeshComponent.h"
#include "DrawDebugHelpers.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "GameFramework/PlayerController.h"
#include "HAL/FileManager.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "UObject/ConstructorHelpers.h"

DEFINE_LOG_CATEGORY_STATIC(LogReplay, Log, All);

namespace
{
	// links.csv 의 열 순서와 같다. 자세는 부품마다 x, y, z, qx, qy, qz, qw 일곱 열이다.
	const TCHAR* const PartNames[] = {TEXT("link1"), TEXT("link2"), TEXT("link3"), TEXT("link4"), TEXT("link5"),
	                                  TEXT("link6"), TEXT("link7"), TEXT("hand"), TEXT("leftfinger"), TEXT("rightfinger")};
	constexpr int32 PoseColumns = 7;

	// 첫 줄(열 이름)을 뺀 각 줄을 숫자로 읽는다. 열이 모자란 줄은 건너뛴다.
	TArray<TArray<double>> LoadNumbers(const FString& File, int32 Columns)
	{
		TArray<FString> Lines;
		FFileHelper::LoadFileToStringArray(Lines, *File);
		TArray<TArray<double>> Rows;
		for (int32 Line = 1; Line < Lines.Num(); ++Line)
		{
			TArray<double> Row;
			Row.Reserve(Columns);
			for (const TCHAR* Cell = *Lines[Line]; *Cell && Row.Num() < Columns;)
			{
				Row.Add(FCString::Atod(Cell));
				while (*Cell && *Cell != TEXT(','))
				{
					++Cell;
				}
				if (*Cell)
				{
					++Cell;
				}
			}
			if (Row.Num() == Columns)
			{
				Rows.Add(MoveTemp(Row));
			}
		}
		return Rows;
	}

	FTransform ReadPose(const double* Cell)
	{
		return FTransform(RosToUnreal(FQuat(Cell[3], Cell[4], Cell[5], Cell[6])), RosToUnreal(FVector(Cell[0], Cell[1], Cell[2])));
	}

	// T 까지 온 마지막 줄
	template <typename RowType>
	int32 RowAt(const TArray<RowType>& Rows, double T)
	{
		return FMath::Max(0, Algo::UpperBoundBy(Rows, T, &RowType::T) - 1);
	}

	void SetColor(UStaticMeshComponent* Component, const FLinearColor& Color)
	{
		Component->CreateDynamicMaterialInstance(0)->SetVectorParameterValue(TEXT("Color"), Color);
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
	for (const FString Name : PartNames)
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
	}
}

void AReplayArm::FindRecords()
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
		Message = FString::Printf(TEXT("%s 에 기록이 없습니다.\nConfig/UserGame.ini 에 RecordsDir=\"//서버/경로\" 를 따옴표까지 적으세요."), *RecordsDir);
	}
}

void AReplayArm::Play(int32 RecordIndex)
{
	Record = RecordIndex;
	Samples.Reset();
	PartPoses.Reset();
	Blocks.Reset();
	Index = 0;
	bPlaying = false;
	Message.Reset();

	const FString Folder = RecordsDir / Records[Record];
	// stamp, t, x, y, z, qx, ...
	for (const TArray<double>& Row : LoadNumbers(Folder / TEXT("states.csv"), 5))
	{
		Samples.Add({Row[1], FVector(Row[2], Row[3], Row[4])});
	}
	const int32 PartCount = Parts.Num();
	for (const TArray<double>& Row : LoadNumbers(Folder / TEXT("links.csv"), 2 + PartCount * PoseColumns))
	{
		for (int32 Part = 0; Part < PartCount; ++Part)
		{
			PartPoses.Add(ReadPose(&Row[2 + Part * PoseColumns]));
		}
	}
	for (const TArray<double>& Row : LoadNumbers(Folder / TEXT("block.csv"), 2 + PoseColumns))
	{
		FTransform Pose = ReadPose(&Row[2]);
		Pose.SetScale3D(FVector(0.05)); // 한 변 5 cm
		Blocks.Add({Row[1], Pose});
	}
	LoadEvents(Folder);
	UE_LOG(LogReplay, Display, TEXT("%s: %d states, %d part poses, %d block poses, %d marks"), *Records[Record], Samples.Num(),
	       PartPoses.Num(), Blocks.Num(), Marks.Num());
	if (Samples.IsEmpty())
	{
		Message = Records[Record] + TEXT(": states.csv 가 비어 있습니다.");
		return;
	}

	const bool bHasArm = PartPoses.Num() == Samples.Num() * PartCount;
	if (!bHasArm)
	{
		PartPoses.Reset();
		Message = TEXT("links.csv 가 없어 집게 위치만 점으로 보여 줍니다.");
	}
	Ball->SetVisibility(!bHasArm);
	for (UStaticMeshComponent* Part : Parts)
	{
		Part->SetVisibility(bHasArm);
	}
	Block->SetVisibility(Blocks.Num() > 0);

	FlushPersistentDebugLines(GetWorld());
	// 로봇 바닥(원점)의 Unreal 축. 빨강 X 앞, 초록 Y 오른쪽, 파랑 Z 위
	DrawDebugLine(GetWorld(), FVector::ZeroVector, FVector(20, 0, 0), FColor::Red, true, -1.f, 0, 0.5f);
	DrawDebugLine(GetWorld(), FVector::ZeroVector, FVector(0, 20, 0), FColor::Green, true, -1.f, 0, 0.5f);
	DrawDebugLine(GetWorld(), FVector::ZeroVector, FVector(0, 0, 20), FColor::Blue, true, -1.f, 0, 0.5f);
	// 집게가 지나간 길 전체. 3 mm 보다 적게 움직인 줄은 합친다
	FVector From = RosToUnreal(Samples[0].Ros);
	for (const FReplaySample& Sample : Samples)
	{
		const FVector To = RosToUnreal(Sample.Ros);
		if (FVector::Dist(From, To) > 0.3)
		{
			DrawDebugLine(GetWorld(), From, To, FColor::Orange, true, -1.f, 0, 0.2f);
			From = To;
		}
	}

	PlayTime = Samples[0].T;
	bPlaying = bJustLoaded = true;
	ShowPose();
}

void AReplayArm::LoadEvents(const FString& Folder)
{
	Stops.Reset();
	Marks.Reset();
	TArray<FString> Lines, Cells;

	// stamp, t, reason, last_input_t, stopped_t
	FFileHelper::LoadFileToStringArray(Lines, *(Folder / TEXT("stops.csv")));
	for (int32 Line = 1; Line < Lines.Num(); ++Line)
	{
		if (Lines[Line].ParseIntoArray(Cells, TEXT(","), false) >= 5)
		{
			const FReplayStop& Stop = Stops.Add_GetRef(
				{FCString::Atod(*Cells[3]), FCString::Atod(*Cells[1]), FCString::Atod(*Cells[4]), Cells[2]});
			Marks.Add({Stop.LastInput, EReplayMark::LastInput});
			Marks.Add({Stop.Requested, EReplayMark::StopRequest});
			if (Stop.Stopped > 0.0)
			{
				Marks.Add({Stop.Stopped, EReplayMark::Stopped});
			}
		}
	}

	// stamp, t, type, reason, last_input_t. 정지는 위에서 읽었다
	Lines.Reset();
	FFileHelper::LoadFileToStringArray(Lines, *(Folder / TEXT("events.csv")));
	const TMap<FString, EReplayMark> Types = {
		{TEXT("resume"), EReplayMark::Resume}, {TEXT("close"), EReplayMark::Grasp}, {TEXT("open"), EReplayMark::Release}};
	for (int32 Line = 1; Line < Lines.Num(); ++Line)
	{
		if (Lines[Line].ParseIntoArray(Cells, TEXT(","), false) >= 3)
		{
			if (const EReplayMark* Type = Types.Find(Cells[2]))
			{
				Marks.Add({FCString::Atod(*Cells[1]), *Type});
			}
		}
	}
	Marks.Sort([](const FReplayMark& A, const FReplayMark& B) { return A.T < B.T; });
}

TOptional<bool> AReplayArm::IsActiveAt(double T) const
{
	TOptional<bool> Active;
	for (const FReplayMark& Mark : Marks)
	{
		if (Mark.Type == EReplayMark::Resume || Mark.Type == EReplayMark::StopRequest)
		{
			if (Mark.T > T)
			{
				// 아직 아무 일도 없었으면 다음 사건의 반대 상태다
				return Active.IsSet() ? Active : TOptional<bool>(Mark.Type == EReplayMark::StopRequest);
			}
			Active = Mark.Type == EReplayMark::Resume;
		}
	}
	return Active;
}

void AReplayArm::Seek(double T)
{
	if (Samples.Num() > 0)
	{
		PlayTime = FMath::Clamp(T, Samples[0].T, Samples.Last().T);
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
	else if (Samples.IsEmpty())
	{
		return;
	}
	else if (Player->WasInputKeyJustPressed(EKeys::SpaceBar))
	{
		if (PlayTime >= Samples.Last().T)
		{
			Seek(Samples[0].T);
		}
		bPlaying = !bPlaying;
		StartedAt = 0.0;
	}
	else if (Player->WasInputKeyJustPressed(EKeys::Right))
	{
		if (const FReplayMark* Next = Marks.FindByPredicate([this](const FReplayMark& Mark) { return Mark.T > PlayTime; }))
		{
			Seek(Next->T);
		}
	}
	else if (Player->WasInputKeyJustPressed(EKeys::Left))
	{
		const int32 Previous = Marks.FindLastByPredicate([this](const FReplayMark& Mark) { return Mark.T < PlayTime; });
		if (Previous != INDEX_NONE)
		{
			Seek(Marks[Previous].T);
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
	if (PlayTime >= Samples.Last().T)
	{
		PlayTime = Samples.Last().T;
		bPlaying = false;
		if (StartedAt > 0.0)
		{
			UE_LOG(LogReplay, Display, TEXT("%s: record %.2f s, played %.2f s"), *Records[Record], Samples.Last().T - Samples[0].T,
			       FPlatformTime::Seconds() - StartedAt);
		}
	}
	ShowPose();
}

void AReplayArm::ShowPose()
{
	Index = RowAt(Samples, PlayTime); // 기록은 100 Hz 라 보간 없이도 매끄럽다
	Ball->SetRelativeLocation(RosToUnreal(Samples[Index].Ros));
	if (PartPoses.Num() > 0)
	{
		for (int32 Part = 0; Part < Parts.Num(); ++Part)
		{
			Parts[Part]->SetRelativeTransform(PartPoses[Index * Parts.Num() + Part]);
		}
	}
	if (Blocks.Num() > 0)
	{
		Block->SetRelativeTransform(Blocks[RowAt(Blocks, PlayTime)].Pose);
	}
}
