#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "ReplayData.h"
#include "ReplayArm.generated.h"

// 기록(records/<이름>/*.csv)을 읽어, 팔과 블록을 같은 빠르기로 다시 보여 준다. 화면 글자와 시간축은 AReplayHUD 가 그린다.
UCLASS(Config = Game)
class AReplayArm : public AActor
{
	GENERATED_BODY()

public:
	AReplayArm();

	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;

	// 그 시각으로 옮기고 멈춘다.
	void Seek(double T);

	// 기록 폴더. 비우면 저장소의 records/. 다른 곳이면 Config/UserGame.ini 에 따옴표로 감싸 적는다.
	UPROPERTY(Config)
	FString RecordsDir;

	// 재생 빠르기. 1 이면 기록과 같다.
	UPROPERTY(EditAnywhere, Category = "Replay")
	float Speed = 1.f;

	// 아래는 HUD 가 읽는다.
	TArray<FString> Records; // 기록 이름. 최근 것부터
	int32 Record = 0;
	FReplayData Data;
	int32 Index = 0; // 지금 보여 주는 줄
	double PlayTime = 0.0;     // 기록의 t 와 같은 시간축 (s)
	bool bPlaying = false;
	FString Message;

private:
	void FindRecords();
	void Play(int32 RecordIndex);
	void HandleKeys();
	void ShowPose();

	UPROPERTY()
	TObjectPtr<UStaticMeshComponent> Ball; // 팔 자세가 없는 예전 기록에서 집게 위치를 보여 준다

	UPROPERTY()
	TObjectPtr<UStaticMeshComponent> Base;

	UPROPERTY()
	TArray<TObjectPtr<UStaticMeshComponent>> Parts;

	UPROPERTY()
	TObjectPtr<UStaticMeshComponent> Block;

	UPROPERTY()
	TObjectPtr<UStaticMeshComponent> Goal;

	bool bJustLoaded = false;
	double StartedAt = 0.0; // 처음부터 끊지 않고 재생하면 시작한 실제 시각 (s), 아니면 0
};
