# 손 제어의 상태가 바뀐 순간 (/handrelay/events)
builtin_interfaces/Time stamp
string type                    # resume, stop, close, open
string reason                  # stop 일 때만. hand_lost 또는 hand_jumped
builtin_interfaces/Time last_input  # stop 일 때만. 마지막으로 따라간 손 입력을 받은 시각
