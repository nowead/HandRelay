#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "ReplayPoint.generated.h"

// states.csv 의 한 줄. 위치는 ROS 값 그대로다 (m, 오른손 좌표계).
struct FReplaySample
{
	double T;
	FVector Ros;
};

// 기록(records/<이름>/states.csv)을 읽어, 집게가 지나간 길을 점 하나로 같은 빠르기로 다시 보여 준다.
UCLASS(Config = Game)
class AReplayPoint : public AActor
{
	GENERATED_BODY()

public:
	AReplayPoint();

	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;

	// ROS 좌표(m, 오른손, y 왼쪽)를 Unreal 좌표(cm, 왼손, Y 오른쪽)로 바꾼다. 변환은 여기서만 한다.
	static FVector RosToUnreal(const FVector& Ros);

	// 기록 폴더. 비우면 저장소의 records/. 다른 곳이면 Config/UserGame.ini 에 따옴표로 감싸 적는다.
	UPROPERTY(Config)
	FString RecordsDir;

	// 재생 빠르기. 1 이면 기록과 같다.
	UPROPERTY(EditAnywhere, Category = "Replay")
	float Speed = 1.f;

private:
	void FindRecords();
	void Play(int32 RecordIndex);
	void ShowStatus() const;

	UPROPERTY()
	TObjectPtr<UStaticMeshComponent> Ball;

	TArray<FString> Records; // 기록 이름. 최근 것부터
	int32 Record = 0;
	TArray<FReplaySample> Samples;
	int32 Index = 0;
	double PlayTime = 0.0;  // 기록의 t 와 같은 시간축 (s)
	double StartedAt = 0.0; // 재생을 시작한 실제 시각 (s)
	bool bPlaying = false;
	FString Message;
};
