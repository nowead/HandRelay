# HandRelay 사용 범위와 출처

HandRelay의 자체 코드와 문서, 실험 자료는 포트폴리오 검토를 위해 제공합니다. 자체 작업물에 대한 오픈소스 사용 허가는 부여하지 않았습니다. 재사용이나 재배포를 원하시면 저장소 작성자와 먼저 협의해 주세요.

## 외부 자료

| 대상 | 출처와 변경 내용 |
|---|---|
| [Unreal Panda 모델](unreal/HandRelayReplay/Content/Panda) | Franka Emika GmbH의 [franka_ros](https://github.com/frankaemika/franka_ros)에서 유래한 MoveIt Panda 메시를 glTF와 Unreal 형식으로 변환했습니다. [변환 내역](unreal/HandRelayReplay/Content/Panda/NOTICE.txt)과 [Apache License 2.0 전문](unreal/HandRelayReplay/Content/Panda/LICENSE.txt)을 함께 제공합니다. |
| [시뮬레이션 모델](sim/model.py) | [franka_description](https://github.com/frankarobotics/franka_description)의 FER 관성과 손가락 충돌 상자 값을 가져와 MoveIt 모델에 적용하고 마찰, 구동력 및 플러그인 설정을 조정했습니다. 해당 원본 자료의 [Apache License 2.0](unreal/HandRelayReplay/Content/Panda/LICENSE.txt)을 따릅니다. |
| [손 추적기](tracker/hand_tracker.py) | MediaPipe Hand Landmarker 모델은 첫 실행 때 Windows의 사용자 데이터 폴더로 내려받습니다. 모델 파일과 웹캠 영상은 배포 자료에서 제외했습니다. |

외부 라이브러리, 엔진과 자산에는 각 제공자의 이용 조건이 적용됩니다. Unreal Engine을 설치한 환경에서 [재생 프로젝트](docs/unreal.md)를 빌드할 수 있습니다.
