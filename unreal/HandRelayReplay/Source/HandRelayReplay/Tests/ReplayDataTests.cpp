#include "../ReplayData.h"

#if WITH_DEV_AUTOMATION_TESTS
#include "HAL/FileManager.h"
#include "Misc/AutomationTest.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"

namespace
{
	struct FReplayFixture
	{
		const FString Folder = FPaths::ProjectSavedDir() / TEXT("Automation") / FGuid::NewGuid().ToString();
		FReplayFixture() { IFileManager::Get().MakeDirectory(*Folder, true); }
		~FReplayFixture() { IFileManager::Get().DeleteDirectory(*Folder, false, true); }
		void Write(const TCHAR* File, const FString& Text) const
		{
			FFileHelper::SaveStringToFile(Text, *(Folder / File), FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
		}
	};
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FReplayInputTest, "HandRelay.Replay.Input",
	EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)

bool FReplayInputTest::RunTest(const FString& Parameters)
{
	FReplayFixture Files;
	FReplayData Data;
	FString Message;
	Files.Write(TEXT("states.csv"), TEXT("stamp,t,x,y,z,qx\n10,0,0.5,-0.2,0.3,0\n11,1,0.5,0,0.3,0\n"));
	Files.Write(TEXT("stops.csv"), TEXT("t,reason,last_input_t,stopped_t\n0,hand_lost,-0.2,0\n0.9,hand_lost,0.7,\n"));
	Files.Write(TEXT("events.csv"), TEXT("t,type,reason,last_input_t\n0.4,resume,,\n"));
	TestTrue(TEXT("full export"), Data.Load(Files.Folder, Message));
	if (!TestEqual(TEXT("two states"), Data.Samples.Num(), 2) || !TestEqual(TEXT("two stops"), Data.Stops.Num(), 2))
	{
		return false;
	}
	TestTrue(TEXT("ROS metres to Unreal centimetres"), RosToUnreal(Data.Samples[0].Ros).Equals(FVector(50, 20, 30)));
	TestTrue(TEXT("zero is measured"), Data.Stops[0].Stopped.IsSet());
	TestFalse(TEXT("empty is missing"), Data.Stops[1].Stopped.IsSet());
	TestTrue(TEXT("already active"), Data.IsActiveAt(-0.1).Get(false));
	TestFalse(TEXT("stop boundary"), Data.IsActiveAt(0).Get(true));
	TestTrue(TEXT("resume boundary"), Data.IsActiveAt(0.4).Get(false));
	for (const TCHAR* Bad : {TEXT("0,0,x,0"), TEXT("0,,0,0"), TEXT("0,nan,0,0"), TEXT("0,0,0,0\n0,1,0,0"), TEXT("1,0,0,0\n0,1,0,0")})
	{
		Files.Write(TEXT("states.csv"), FString(TEXT("t,x,y,z\n")) + Bad);
		TestFalse(TEXT("reject corrupt samples"), Data.Load(Files.Folder, Message));
		TestTrue(TEXT("no stale data"), Data.Samples.IsEmpty() && Data.Marks.IsEmpty() && Data.Stops.IsEmpty());
	}
	return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FReplayAlignmentTest, "HandRelay.Replay.Alignment",
	EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)

bool FReplayAlignmentTest::RunTest(const FString& Parameters)
{
	FReplayFixture Files;
	FReplayData Data;
	FString Message, Header = TEXT("t"), Poses;
	for (const TCHAR* Part : FReplayData::PartNames)
	{
		for (const TCHAR* Field : {TEXT("x"), TEXT("y"), TEXT("z"), TEXT("qx"), TEXT("qy"), TEXT("qz"), TEXT("qw")})
		{
			Header += FString::Printf(TEXT(",panda_%s_%s"), Part, Field);
		}
		Poses += TEXT(",0,0,0,0,0,0,1");
	}
	Files.Write(TEXT("states.csv"), TEXT("t,x,y,z\n0,0,0,0\n1,0,0,1\n"));
	Files.Write(TEXT("links.csv"), Header + TEXT("\n0") + Poses + TEXT("\n1") + Poses);
	Files.Write(TEXT("block.csv"), TEXT("t,x,y,z,qx,qy,qz,qw\n0,0,0,0,0,0,0,0\n"));
	TestTrue(TEXT("demo export"), Data.Load(Files.Folder, Message));
	TestEqual(TEXT("poses per state"), Data.PartPoses.Num(), 20);
	TestTrue(TEXT("reject zero quaternion"), Data.Blocks.IsEmpty());
	Files.Write(TEXT("links.csv"), Header + TEXT("\n0") + Poses + TEXT("\n0.9") + Poses);
	TestTrue(TEXT("preserve valid trajectory"), Data.Load(Files.Folder, Message));
	TestTrue(TEXT("reject shifted timestamps with equal row count"), Data.PartPoses.IsEmpty());
	TestFalse(TEXT("visible warning"), Message.IsEmpty());
	return true;
}
#endif
