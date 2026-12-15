using UnrealBuildTool;

public class HandRelayReplayEditorTarget : TargetRules
{
	public HandRelayReplayEditorTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Editor;
		DefaultBuildSettings = BuildSettingsVersion.Latest;
		IncludeOrderVersion = EngineIncludeOrderVersion.Latest;
		ExtraModuleNames.Add("HandRelayReplay");
	}
}
