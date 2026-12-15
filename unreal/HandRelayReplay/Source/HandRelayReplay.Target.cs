using UnrealBuildTool;

public class HandRelayReplayTarget : TargetRules
{
	public HandRelayReplayTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Game;
		DefaultBuildSettings = BuildSettingsVersion.Latest;
		IncludeOrderVersion = EngineIncludeOrderVersion.Latest;
		ExtraModuleNames.Add("HandRelayReplay");
	}
}
