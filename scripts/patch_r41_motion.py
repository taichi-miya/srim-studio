"""R41：設定の「動き」の既定を「動かす」にする（Windows のアニメーション効果に従わない）。何度走らせても同じ結果。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sub(path, old, new):
    p = ROOT / path
    s = p.read_text(encoding="utf-8")
    if new in s:
        return
    assert s.count(old) == 1, (path, old)
    p.write_text(s.replace(old, new), encoding="utf-8")


sub("srim_studio/core/config.py",
    '    motion: str = "system"   # 動き："system"（Windows のアニメーション効果どおり）| "reduce" | "full"\n',
    '    # 動き："full"（動かす。既定）| "reduce"（減らす）。待ちの印は Windows の「アニメーション効果」に関係なく回す（本人 2026-12-15）。\n'
    '    # 前の版の "system"（Windows どおり）は読み込むときに "full" にする（既定のまま保存された値と見分けられないため）\n'
    '    motion: str = "full"\n')
sub("srim_studio/core/config.py",
    '    if kw.get("motion") not in (None, "system", "reduce", "full"):\n        kw.pop("motion")\n',
    '    if kw.get("motion") == "system":\n        kw["motion"] = "full"\n'
    '    if kw.get("motion") not in (None, "reduce", "full"):\n        kw.pop("motion")\n')
sub("srim_studio/app/backend.py", 'MOTIONS = ("system", "reduce", "full")', 'MOTIONS = ("full", "reduce")')
sub("srim_studio/app/backend.py",
    '["動きは「Windows に合わせる」「減らす」「減らさない」のどれかです。"]',
    '["動きは「動かす」「減らす」のどちらかです。"]')
sub("srim_studio/app/backend.py",
    '''    @staticmethod
    def _system_animations() -> bool:
        """Windows の「アニメーション効果」。読めなければオン。"""
        try:
            import ctypes
            v = ctypes.c_int(1)
            if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(v), 0):   # SPI_GETCLIENTAREAANIMATION
                return bool(v.value)
        except (AttributeError, OSError):
            pass
        return True

    def _reduce_motion(self) -> bool:
        m = getattr(self._cfg, "motion", "system")
        return m == "reduce" or (m == "system" and not self._system_animations())
''', '''    def _reduce_motion(self) -> bool:
        """設定の「動き」が「減らす」のときだけ。Windows の「アニメーション効果」には従わない（R41、本人 2026-12-15）。"""
        return getattr(self._cfg, "motion", "full") == "reduce"
''')
print("ok")
