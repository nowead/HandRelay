"""손가락 벌림에서 집게 상태가 바뀌는 순간만 골라낸다."""

PINCH_CLOSE = 0.3
PINCH_OPEN = 0.5
OPEN_FRAMES = 3  # carry2 에서 관측한 한두 프레임의 인식 오류를 거른다.


class PinchFilter:
    def __init__(self, pinch_close=PINCH_CLOSE, pinch_open=PINCH_OPEN, open_frames=OPEN_FRAMES):
        self.pinch_close = pinch_close
        self.pinch_open = pinch_open
        self.open_frames = open_frames
        self.reset()

    def reset(self):
        # 재개할 때 벌린 손이 보여도, 한 번 모을 때까지 집게를 그대로 둔다.
        self.closed = None
        self.streak = 0

    def update(self, pinch, *, ready=True):
        """한 프레임을 처리하고 새 명령(close, open) 또는 None 을 돌려준다. 손이 안 보이면 pinch 는 None."""
        self.streak = self.streak + 1 if pinch is not None and pinch > self.pinch_open else 0
        if not ready or pinch is None:
            return None
        if pinch < self.pinch_close and self.closed is not True:
            self.closed = True
            return "close"
        if self.streak >= self.open_frames and self.closed:
            self.closed = False
            return "open"
        return None
