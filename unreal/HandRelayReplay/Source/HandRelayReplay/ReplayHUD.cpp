#include "ReplayHUD.h"

#include "CanvasItem.h"
#include "Engine/Canvas.h"
#include "Engine/Engine.h"
#include "GameFramework/PlayerController.h"
#include "ReplayArm.h"
#include "Styling/CoreStyle.h"

namespace
{
	struct FMarkStyle
	{
		const TCHAR* Name;
		FLinearColor Color;
		bool bAbove; // 정지와 재개는 시간축 위에, 집게는 아래에 그린다
	};

	// EReplayMark 순서
	const FMarkStyle MarkStyles[] = {
		{TEXT("재개"), FLinearColor(0.1f, 0.8f, 0.2f), true},
		{TEXT("마지막 입력"), FLinearColor(1.f, 0.75f, 0.05f), true},
		{TEXT("정지 요청"), FLinearColor(1.f, 0.2f, 0.02f), true},
		{TEXT("실제 정지"), FLinearColor(0.6f, 0.02f, 0.02f), true},
		{TEXT("닫기"), FLinearColor(0.05f, 0.4f, 1.f), false},
		{TEXT("열기"), FLinearColor(0.4f, 0.8f, 1.f), false},
	};

	const FMarkStyle& StyleOf(const FReplayMark& Mark)
	{
		return MarkStyles[static_cast<int32>(Mark.Type)];
	}

	FString ReasonText(const FString& Reason)
	{
		return Reason == TEXT("hand_lost") ? TEXT("손 놓침") : Reason == TEXT("hand_jumped") ? TEXT("손 튐") : Reason;
	}
}

void AReplayHUD::BeginPlay()
{
	Super::BeginPlay();
	// 시간축을 누를 수 있게 커서를 보인다. 카메라는 오른쪽 단추를 누르고 끌 때만 돈다.
	PlayerOwner->bShowMouseCursor = true;
	FInputModeGameAndUI Mode;
	Mode.SetHideCursorDuringCapture(false);
	PlayerOwner->SetInputMode(Mode);
}

void AReplayHUD::DrawHUD()
{
	Super::DrawHUD();
	const bool bLook = PlayerOwner->IsInputKeyDown(EKeys::RightMouseButton);
	PlayerOwner->ResetIgnoreLookInput();
	PlayerOwner->SetIgnoreLookInput(!bLook);

	Scale = Canvas->SizeY / 720.f;
	if (Arm)
	{
		DrawInfo();
		if (Arm->Data.Samples.Num() > 1)
		{
			DrawTimeline();
		}
	}
}

float AReplayHUD::Write(const FString& Text, float X, float Y, const FLinearColor& Color)
{
	// 글꼴은 한글이 있는 편집기 기본 글꼴로 바꾼다. 처음에 넘기는 글꼴은 실행 중에 글자를 만드는 방식을 고르는 데에만 쓰인다.
	FCanvasTextItem Item(FVector2D(X, Y), FText::FromString(Text), GEngine->GetMediumFont(), Color);
	Item.SlateFontInfo = FCoreStyle::GetDefaultFontStyle("Regular", FMath::RoundToInt(11.f * Scale));
	Item.EnableShadow(FLinearColor::Black);
	Canvas->DrawItem(Item);
	return Item.DrawnSize.X;
}

void AReplayHUD::DrawInfo()
{
	const float Line = 22.f * Scale;
	const float X = 24.f * Scale;
	const float ValueX = X + 110.f * Scale;
	float Y = 20.f * Scale;
	auto Row = [&](const TCHAR* Name, const FString& Value, const FLinearColor& Color = FLinearColor::White)
	{
		Write(Name, X, Y, FLinearColor(0.6f, 0.6f, 0.6f));
		Write(Value, ValueX, Y, Color);
		Y += Line;
	};

	TArray<FString> Messages;
	Arm->Message.ParseIntoArrayLines(Messages);
	const double T = Arm->PlayTime;
	const bool bHasSamples = Arm->Data.Samples.Num() > 0;
	const FReplayStop* Stop = bHasSamples && Arm->Data.IsActiveAt(T).IsSet()
		? Arm->Data.Stops.FindByPredicate([&](const FReplayStop& S) {
			// 마지막 입력부터 다음 재개까지 이 정지를 보여 준다
			const FReplayMark* Resume = Arm->Data.Marks.FindByPredicate(
				[&](const FReplayMark& Mark) { return Mark.Type == EReplayMark::Resume && Mark.T > S.Requested; });
			return S.LastInput <= T && (!Resume || T < Resume->T);
		})
		: nullptr;
	DrawRect(FLinearColor(0.005f, 0.014f, 0.026f, 0.86f), 12.f * Scale, 12.f * Scale, 390.f * Scale,
	         (5 * bHasSamples + 4 * (Stop != nullptr) + Messages.Num()) * Line + 18.f * Scale);

	for (const FString& Text : Messages)
	{
		Write(Text, X, Y, FLinearColor(1.f, 0.75f, 0.05f));
		Y += Line;
	}
	if (!bHasSamples)
	{
		return;
	}

	const FVector Ros = Arm->Data.Samples[Arm->Index].Ros;
	const FVector Here = RosToUnreal(Ros);
	const TOptional<bool> Active = Arm->Data.IsActiveAt(T);
	Row(TEXT("기록"), FString::Printf(TEXT("%s  (%d/%d)"), *Arm->Records[Arm->Record], Arm->Record + 1, Arm->Records.Num()));
	// 첫 줄이 열 이름이므로 파일의 줄 번호는 Index + 2 다
	Row(TEXT("시각 t"), FString::Printf(TEXT("%.3f s   states.csv %d번째 줄"), T, Arm->Index + 2));
	Row(TEXT("상태"), !Active.IsSet() ? TEXT("손 제어 없음") : *Active ? TEXT("조종") : TEXT("대기"),
	    Active.Get(false) ? MarkStyles[0].Color : FLinearColor::White);
	Row(TEXT("집게 ROS"), FString::Printf(TEXT("x %+.3f   y %+.3f   z %+.3f m"), Ros.X, Ros.Y, Ros.Z));
	Row(TEXT("집게 Unreal"), FString::Printf(TEXT("X %+.1f   Y %+.1f   Z %+.1f cm"), Here.X, Here.Y, Here.Z));
	if (Stop)
	{
		Row(TEXT("정지 이유"), FString::Printf(TEXT("%s  (정지 %d/%d)"), *ReasonText(Stop->Reason),
		                                       static_cast<int32>(Stop - Arm->Data.Stops.GetData()) + 1, Arm->Data.Stops.Num()));
		Row(TEXT("마지막 입력"), FString::Printf(TEXT("%.3f s"), Stop->LastInput));
		Row(TEXT("정지 요청"), FString::Printf(TEXT("%.3f s   (+%.2f)"), Stop->Requested, Stop->Requested - Stop->LastInput));
		Row(TEXT("실제 정지"), Stop->Stopped.IsSet()
			? FString::Printf(TEXT("%.3f s   (+%.2f)"), Stop->Stopped.GetValue(), Stop->Stopped.GetValue() - Stop->LastInput)
			: FString(TEXT("확인 못 함")));
	}
}

void AReplayHUD::DrawTimeline()
{
	const float Left = 40.f * Scale;
	const float Width = Canvas->SizeX - 2.f * Left;
	const float Height = 14.f * Scale;
	const float Top = Canvas->SizeY - 78.f * Scale;
	const double First = Arm->Data.Samples[0].T;
	const double Length = Arm->Data.Samples.Last().T - First;
	if (Length <= 0.0 || Width <= 0.f)
	{
		return;
	}
	auto ToX = [&](double T) { return Left + static_cast<float>((FMath::Clamp(T, First, First + Length) - First) / Length) * Width; };

	// 왼쪽 단추: 시간축 위에서 누르면 끌 동안 그 시각으로 간다. 표시 가까이를 누르면 표시의 시각에 맞춘다.
	float MouseX = 0.f, MouseY = 0.f;
	const bool bMouse = PlayerOwner->GetMousePosition(MouseX, MouseY);
	if (bMouse && PlayerOwner->WasInputKeyJustPressed(EKeys::LeftMouseButton))
	{
		bDragging = FMath::Abs(MouseY - (Top + Height / 2)) < 24.f * Scale && MouseX > Left - Height && MouseX < Left + Width + Height;
	}
	bDragging &= PlayerOwner->IsInputKeyDown(EKeys::LeftMouseButton);
	if (bMouse && bDragging)
	{
		double T = First + (MouseX - Left) / Width * Length;
		float Nearest = 5.f * Scale;
		for (const FReplayMark& Mark : Arm->Data.Marks)
		{
			const float Distance = FMath::Abs(ToX(Mark.T) - MouseX);
			if (Distance < Nearest)
			{
				Nearest = Distance;
				T = Mark.T;
			}
		}
		Arm->Seek(T);
	}

	// 막대: 조종은 초록, 대기는 회색
	DrawRect(FLinearColor(0.005f, 0.014f, 0.026f, 0.90f), 0.f, Top - 34.f * Scale, Canvas->SizeX, 112.f * Scale);
	DrawRect(FLinearColor(0.25f, 0.25f, 0.25f), Left, Top, Width, Height);
	double From = First;
	auto DrawActive = [&](double To)
	{
		if (Arm->Data.IsActiveAt(From).Get(false))
		{
			DrawRect(FLinearColor(0.03f, 0.25f, 0.06f), ToX(From), Top, ToX(To) - ToX(From), Height);
		}
		From = To;
	};
	for (const FReplayMark& Mark : Arm->Data.Marks)
	{
		if (Mark.Type == EReplayMark::Resume || Mark.Type == EReplayMark::StopRequest)
		{
			DrawActive(Mark.T);
		}
	}
	DrawActive(Arm->Data.Samples.Last().T);

	const FReplayMark* Here = nullptr;
	for (const FReplayMark& Mark : Arm->Data.Marks)
	{
		const FMarkStyle& Style = StyleOf(Mark);
		const float Tick = 12.f * Scale;
		DrawRect(Style.Color, ToX(Mark.T) - Scale, Style.bAbove ? Top - Tick : Top + Height, 2.f * Scale, Tick);
		if (Mark.T == Arm->PlayTime)
		{
			Here = &Mark;
		}
	}

	const float Now = ToX(Arm->PlayTime);
	DrawRect(FLinearColor::White, Now - Scale, Top - 4.f * Scale, 2.f * Scale, Height + 8.f * Scale);
	if (Here)
	{
		Write(StyleOf(*Here).Name, FMath::Min(Now + 6.f * Scale, Left + Width - 80.f * Scale), Top - 32.f * Scale);
	}

	float X = Left;
	const float Below = Top + Height + 14.f * Scale;
	for (const FMarkStyle& Style : MarkStyles)
	{
		DrawRect(Style.Color, X, Below + 5.f * Scale, 10.f * Scale, 10.f * Scale);
		X += 15.f * Scale;
		X += Write(Style.Name, X, Below) + 14.f * Scale;
	}
	Write(FString::Printf(TEXT("%s  %.1f / %.1f s  ×%.1f"), Arm->bPlaying ? TEXT("재생") : TEXT("멈춤"), Arm->PlayTime - First, Length, Arm->Speed),
	      Left + Width - 210.f * Scale, Below);
	Write(TEXT("Space 재생·멈춤   ← → 앞뒤 사건   시간축 누르기: 그 시각으로   N 다음 기록   R 처음부터   오른쪽 단추로 끌기: 둘러보기   WASD QE 이동"),
	      Left, Below + 22.f * Scale, FLinearColor(0.6f, 0.6f, 0.6f));
}
