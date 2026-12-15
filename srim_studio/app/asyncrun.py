"""重い処理を別スレッドで回し、結果を GUI スレッドのコールバックへ戻す。"""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, Signal, Slot


class AsyncRunner(QObject):
    _finished = Signal(object, object, bool, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._finished.connect(self._deliver, Qt.ConnectionType.QueuedConnection)

    def submit(self, fn, *args, on_done=None, on_error=None) -> None:
        def body():
            try:
                ok, payload = True, fn(*args)
            except Exception as e:  # noqa: BLE001  どんな失敗も GUI へ渡す
                ok, payload = False, e
            try:
                self._finished.emit(on_done, on_error, ok, payload)
            except RuntimeError:
                pass  # 終了処理で自分が先に消えた

        threading.Thread(target=body, daemon=True).start()

    @Slot(object, object, bool, object)
    def _deliver(self, on_done, on_error, ok: bool, payload) -> None:
        cb = on_done if ok else on_error
        if cb is not None:
            cb(payload)
