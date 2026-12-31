# Unreal에서 기록 재생하기

[프로젝트 소개](../README.md) · [시뮬레이션 기록 만들기](experiments.md#기록)

## 공개 예제로 시작하기

[시연 영상](assets/occlusion1.mp4)에서 웹캠으로 조종했던 `occlusion1`을 먼저 볼 수 있다. [재생용 ZIP](../examples/replay.zip)에 전체 팔과 블록을 재생하는 데 필요한 데이터가 있다. Windows의 Unreal Engine 5.8과 Visual Studio 2022의 C++ 게임 개발 도구를 사용한다. 이 절차에서는 웹캠이나 ROS를 실행하지 않는다.

1. Windows 로컬 경로에 저장소를 받는다. 저장소 루트의 PowerShell에서 아래 명령으로 예제를 푼다.
2. `unreal/HandRelayReplay/HandRelayReplay.uproject`를 열고 모듈을 빌드한 다음 Play를 누른다. 별도 설정과 `records/`가 없으면 `examples/replay/`를 자동으로 읽는다.
3. 시간축에서 첫 번째 빨간 정지 표시를 선택한다. 마지막 입력이 19.682초, 정지 요청이 19.901초, 실제 정지가 20.270초인지 확인한다. 오른쪽 화살표를 누르면 28.672초의 재개 지점으로 이동한다.

```powershell
Expand-Archive -LiteralPath .\examples\replay.zip -DestinationPath .\examples\replay
```

여러 기록이 있거나 정해진 시각을 바로 열고 싶다면 빌드 후 아래처럼 실행한다. `-ReplayDemo`는 공개 예제를 선택하고 `-ReplayAtMs`는 기록의 상대 시각을 밀리초로 받는다.

```powershell
$editor = "C:\Program Files\Epic Games\UE_5.8\Engine\Binaries\Win64\UnrealEditor.exe"
$project = (Resolve-Path .\unreal\HandRelayReplay\HandRelayReplay.uproject).Path
& $editor $project -game -ReplayDemo -ReplayAtMs=20270
```

## 직접 수집한 기록 열기

1. Windows 쪽 폴더에 저장소를 받는다. 빌드 결과가 수 GB 이므로 OneDrive 로 동기화되는 폴더는 피한다.
2. 기록이 WSL 에 있으면 `unreal/HandRelayReplay/Config/UserGame.ini` 를 만들어 위치를 적는다. 이 파일은 git 에 올리지 않는다.
   경로를 따옴표로 감싸야 한다. 없으면 `//` 뒤가 주석으로 처리된다. 파일이 없으면 저장소의 `records/` 를 읽는다.

   ```ini
   [/Script/HandRelayReplay.ReplayArm]
   RecordsDir="//wsl.localhost/<배포판>/home/<사용자>/HandRelay/records"
   ```

3. `HandRelayReplay.uproject` 를 열고(처음에는 빌드할지 물으면 예) Play 를 누른다. 가장 최근 기록부터 재생한다.

| 조작 | 동작 |
|---|---|
| `Space` | 재생 / 멈춤 |
| `←` `→` | 앞 / 뒤 사건의 시각으로 가서 멈춤 |
| 시간축을 누르거나 끌기 | 그 시각으로 가서 멈춤. 표시 가까이를 누르면 그 사건의 시각에 맞춘다 |
| `N` | 다음 기록 |
| `R` | 처음부터 다시 |
| 오른쪽 단추로 끌기, `W` `A` `S` `D` `Q` `E` | 카메라 이동 |

- 시간축의 초록은 조종, 회색은 대기다. 위쪽 표시는 재개와 정지의 세 시각, 아래쪽은 집게 닫기와 열기 명령이다. 물체를 잡았는지는 블록의 움직임으로 확인한다.
- 왼쪽 위에는 지금 보여 주는 `states.csv` 의 줄 번호와 집게 위치가 나온다. 그 줄의 `x, y, z` 와 바로 비교할 수 있다.
- 주황 선은 기록 전체에서 집게(`panda_hand`)가 지나간 길이다.
- `links.csv`가 없거나 `states.csv`의 대응하는 시각과 일치하지 않으면 팔을 숨기고 집게 위치만 점으로 표시한다. `bag/`이 있으면 [CSV 내보내기](experiments.md#기록)로 복구할 수 있다.

팔의 각 부품은 ROS가 계산해 `links.csv`에 기록한 자세를 사용한다. 재생 시각에 도달한 마지막 행을 선택하고, `states.csv`와 시각이 같은지 확인한다. 블록은 별도 시계열에서 같은 방식으로 찾는다.
변환은 `ReplayTypes.h` 의 `RosToUnreal` 두 함수에서만 한다. 기록 파일의 값은 ROS 그대로다.

| | ROS (`panda_link0`) | Unreal |
|---|---|---|
| 단위 | m | cm |
| 축 | 오른손 좌표계. x 앞, y 왼쪽, z 위 | 왼손 좌표계. X 앞, Y 오른쪽, Z 위 |
| 위치 | (x, y, z) | (100x, −100y, 100z) |
| 자세 (쿼터니언) | (x, y, z, w) | (−x, y, −z, w) |

끊지 않고 끝까지 재생하면 기록의 길이와 실제로 걸린 시간을 로그(`LogReplay`)에 남긴다.

## 자동화 검증

[재생 로더](../unreal/HandRelayReplay/Source/HandRelayReplay/ReplayData.cpp)는 원본과 공개 예제의 열 순서, 좌표, 시각, 회전을 검사한다. 시각이 역행하거나 잘못된 좌표가 있으면 그 기록의 재생을 중단하고 이전 자세를 지운다. 블록 또는 팔 자세만 손상되면 해당 부분을 숨기고 메시지를 표시한다. 정지 시각이 빈 경우와 0초인 경우도 구별한다.

모듈을 빌드하고 위의 `$project`를 설정한 뒤 아래 명령으로 [엔진 테스트](../unreal/HandRelayReplay/Source/HandRelayReplay/Tests/ReplayDataTests.cpp)를 실행할 수 있다.

```powershell
& "C:\Program Files\Epic Games\UE_5.8\Engine\Binaries\Win64\UnrealEditor-Cmd.exe" $project -unattended -NullRHI -NoSound "-ExecCmds=Automation RunTests HandRelay.Replay" "-TestExit=Automation Test Queue Empty"
```

팔 메시(`Content/Panda`)는 Franka 의 [franka_ros](https://github.com/frankaemika/franka_ros) 에서 온 것이고 Apache License 2.0 을 따른다.
