# 웹캠 영상 한 장에서 읽은 손 입력 (/hand). 값의 뜻은 tracker/hand_tracker.py 에 있다.
builtin_interfaces/Time stamp  # 손 다리(teleop/hand_bridge.py)에 도착한 시각. 웹캠에서 여기까지 오는 지연은 들어 있지 않다
bool visible                   # 손이 보이는가. 아니면 x, y, pinch, height 는 0
float64 x                      # 손바닥 중심 (화면 너비 단위). 오른쪽이 +
float64 y                      # 아래쪽이 +
float64 pinch                  # 엄지 끝과 검지 끝 사이 (손 크기에 대한 비율)
int8 height                    # 높이 키. 1 위, -1 아래, 0 안 누름
bool space                     # 재개 키
