#include "ReplayData.h"

#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include <charconv>

namespace
{
	// Atod는 빈 셀이나 잘못된 숫자도 0으로 읽는다. 변환이 끝난 위치까지 검사한다.
	bool ReadNumber(const FString& Cell, double& Value)
	{
		const auto Text = StringCast<ANSICHAR>(*Cell);
		const char* End = Text.Get() + Text.Length();
		const auto Result = std::from_chars(Text.Get(), End, Value);
		return Result.ec == std::errc{} && Result.ptr == End && FMath::IsFinite(Value);
	}

	// 원본의 stamp는 시뮬레이터 절대 시각이다. 공개 예제에서는 제외하고 t부터 저장한다.
	template <typename Visitor>
	bool ReadRows(const FString& File, const FString& Prefix, Visitor Visit)
	{
		TArray<FString> Lines, Cells;
		if (!FFileHelper::LoadFileToStringArray(Lines, *File) || Lines.IsEmpty())
		{
			return false;
		}
		const bool bStamped = Lines[0].RemoveFromStart(TEXT("stamp,"));
		if (Lines[0] != Prefix && !Lines[0].StartsWith(Prefix + TEXT(",")))
		{
			return false;
		}
		const int32 Skip = bStamped ? 1 : 0;
		const int32 Required = Prefix.ParseIntoArray(Cells, TEXT(","), false);
		for (int32 Line = 1; Line < Lines.Num(); ++Line)
		{
			Lines[Line].ParseIntoArray(Cells, TEXT(","), false);
			if (Cells.Num() < Skip + Required || !Visit(Cells.GetData() + Skip))
			{
				return false;
			}
		}
		return true;
	}

	bool ReadPoint(const FString* Cells, FVector& Point)
	{
		return ReadNumber(Cells[0], Point.X) && ReadNumber(Cells[1], Point.Y) && ReadNumber(Cells[2], Point.Z);
	}

	bool ReadPose(const FString* Cells, FTransform& Pose)
	{
		FVector Position;
		FQuat Rotation;
		if (!ReadPoint(Cells, Position) || !ReadNumber(Cells[3], Rotation.X) || !ReadNumber(Cells[4], Rotation.Y)
		    || !ReadNumber(Cells[5], Rotation.Z) || !ReadNumber(Cells[6], Rotation.W)
		    || !FMath::IsNearlyEqual(Rotation.SizeSquared(), 1.0, 0.001))
		{
			return false;
		}
		// CSV의 소수점 여섯 자리 반올림 오차만 보정한다.
		Pose = FTransform(RosToUnreal(Rotation.GetNormalized()), RosToUnreal(Position));
		return true;
	}

	FString LinksHeader()
	{
		FString Header = TEXT("t");
		for (const TCHAR* Part : FReplayData::PartNames)
		{
			for (const TCHAR* Axis : {TEXT("x"), TEXT("y"), TEXT("z"), TEXT("qx"), TEXT("qy"), TEXT("qz"), TEXT("qw")})
			{
				Header += FString::Printf(TEXT(",panda_%s_%s"), Part, Axis);
			}
		}
		return Header;
	}
}

bool FReplayData::Load(const FString& Folder, FString& Message)
{
	*this = FReplayData();
	Message.Reset();
	const bool bStates = ReadRows(Folder / TEXT("states.csv"), TEXT("t,x,y,z"), [this](const FString* Row)
	{
		FReplaySample Sample;
		if (!ReadNumber(Row[0], Sample.T) || !ReadPoint(Row + 1, Sample.Ros)
		    || (!Samples.IsEmpty() && Sample.T <= Samples.Last().T))
		{
			return false;
		}
		Samples.Add(Sample);
		return true;
	});
	if (!bStates || Samples.IsEmpty())
	{
		Samples.Reset();
		Message = TEXT("states.csv의 열 이름, 좌표 또는 시각 순서를 확인하세요.");
		return false;
	}

	int32 Frame = 0;
	constexpr int32 PartCount = UE_ARRAY_COUNT(PartNames);
	const bool bLinks = ReadRows(Folder / TEXT("links.csv"), LinksHeader(), [&](const FString* Row)
	{
		double T;
		if (!Samples.IsValidIndex(Frame) || !ReadNumber(Row[0], T) || T != Samples[Frame].T)
		{
			return false;
		}
		for (int32 Part = 0; Part < PartCount; ++Part)
		{
			FTransform Pose;
			if (!ReadPose(Row + 1 + 7 * Part, Pose))
			{
				return false;
			}
			PartPoses.Add(Pose);
		}
		++Frame;
		return true;
	});
	if (!bLinks || Frame != Samples.Num())
	{
		PartPoses.Reset();
		Message = TEXT("links.csv 누락 또는 자세·시각 오류로 집게 위치만 표시합니다.\n");
	}

	const bool bBlocks = ReadRows(Folder / TEXT("block.csv"), TEXT("t,x,y,z,qx,qy,qz,qw"), [this](const FString* Row)
	{
		FReplayBlock Block;
		if (!ReadNumber(Row[0], Block.T) || !ReadPose(Row + 1, Block.Pose)
		    || (!Blocks.IsEmpty() && Block.T <= Blocks.Last().T))
		{
			return false;
		}
		Block.Pose.SetScale3D(FVector(0.05));
		Blocks.Add(Block);
		return true;
	});
	if (!bBlocks)
	{
		Blocks.Reset();
		if (FPaths::FileExists(Folder / TEXT("block.csv")))
		{
			Message += TEXT("블록 자세 또는 시각 오류로 블록을 숨겼습니다.\n");
		}
	}

	const bool bStops = ReadRows(Folder / TEXT("stops.csv"), TEXT("t,reason,last_input_t,stopped_t"), [this](const FString* Row)
	{
		FReplayStop Stop;
		if (!ReadNumber(Row[0], Stop.Requested) || !ReadNumber(Row[2], Stop.LastInput) || Stop.LastInput > Stop.Requested)
		{
			return false;
		}
		Stop.Reason = Row[1];
		if (!Row[3].IsEmpty())
		{
			double T;
			if (!ReadNumber(Row[3], T) || T < Stop.Requested)
			{
				return false;
			}
			Stop.Stopped = T;
		}
		Stops.Add(MoveTemp(Stop));
		return true;
	});
	if (!bStops)
	{
		Stops.Reset();
		if (FPaths::FileExists(Folder / TEXT("stops.csv")))
		{
			Message += TEXT("정지 시각 오류로 실제 정지는 표시하지 않습니다.\n");
		}
	}
	const bool bHaveStops = !Stops.IsEmpty();
	const bool bEvents = ReadRows(Folder / TEXT("events.csv"), TEXT("t,type,reason,last_input_t"), [&](const FString* Row)
	{
		double T;
		if (!ReadNumber(Row[0], T))
		{
			return false;
		}
		if (Row[1] == TEXT("resume")) Marks.Add({T, EReplayMark::Resume});
		else if (Row[1] == TEXT("close")) Marks.Add({T, EReplayMark::Grasp});
		else if (Row[1] == TEXT("open")) Marks.Add({T, EReplayMark::Release});
		else if (!bHaveStops && Row[1] == TEXT("stop"))
		{
			double Last;
			if (!ReadNumber(Row[3], Last) || Last > T)
			{
				return false;
			}
			Stops.Add({Last, T, {}, Row[2]});
		}
		return true;
	});
	if (!bEvents)
	{
		Marks.Reset();
		if (!bHaveStops) Stops.Reset();
		if (FPaths::FileExists(Folder / TEXT("events.csv")))
		{
			Message += TEXT("events.csv의 열과 시각을 확인하세요.\n");
		}
	}
	for (const FReplayStop& Stop : Stops)
	{
		Marks.Add({Stop.LastInput, EReplayMark::LastInput});
		Marks.Add({Stop.Requested, EReplayMark::StopRequest});
		if (Stop.Stopped.IsSet())
		{
			Marks.Add({Stop.Stopped.GetValue(), EReplayMark::Stopped});
		}
	}
	Marks.StableSort([](const FReplayMark& A, const FReplayMark& B) { return A.T < B.T; });
	return true;
}

TOptional<bool> FReplayData::IsActiveAt(double Time) const
{
	TOptional<bool> Active;
	for (const FReplayMark& Mark : Marks)
	{
		if (Mark.Type == EReplayMark::Resume || Mark.Type == EReplayMark::StopRequest)
		{
			if (Mark.T > Time)
			{
				// 중간에 기록을 시작했다면 첫 정지 전까지는 조종 중이다.
				return Active.IsSet() ? Active : TOptional<bool>(Mark.Type == EReplayMark::StopRequest);
			}
			Active = Mark.Type == EReplayMark::Resume;
		}
	}
	return Active;
}
