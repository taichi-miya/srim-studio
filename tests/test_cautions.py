"""出典つきの注意書き（2026-12-15 指導教員のコメント）：dpa の目的なら K-P、Full cascade の空孔数は多め、W などの E_d には議論。"""
import shutil

from test_outputs import _job, _merged
from test_ui_calc_redesign import _calc_page
from test_ui_citations import _o_atom
from test_ui_shell import app_window, click, find, no_qt_messages, open_app, process  # noqa: F401

from srim_studio.core import cautions
from srim_studio.core.ed.model import load_db
from srim_studio.core.outputs import Chunk, finalize_job


def test_dpa_caution_only_for_full_cascade():
    assert cautions.dpa_caution_ja(1) == "" and cautions.dpa_caution_en(1) == ""
    for code in (2, 5, 7):
        assert "Agarwal" in cautions.dpa_caution_ja(code) and "Stoller" in cautions.dpa_caution_ja(code)
        assert "10.1016" not in cautions.dpa_caution_en(code)          # 雑誌名・巻・ページで書く
        assert "Nucl. Instrum. Methods Phys. Res. B 503 (2021)" in cautions.dpa_caution_en(code)
        assert "Curr. Opin. Solid State Mater. Sci. 27 (2023) 101120" in cautions.dpa_caution_en(code)
    assert "K-P quick" in cautions.fc_mode_text() and "Lin ら 2023" in cautions.fc_mode_text()


def test_ed_spread_for_w_and_fe_only():
    recs, srcs = load_db()
    w = cautions.ed_spread("W", recs, srcs)
    assert "51〜95.9 eV" in w and "Nordlund ら 2018" in w and "Konobeyev ら 2017" in w
    assert "Maury ら 1978" in w and "42〜44 eV" in w and w.endswith("出典を書いてください。")
    assert "ASTM International 1994" in cautions.ed_spread("Fe", recs, srcs)   # 団体名に「ら」を付けない
    hits = sorted(e for e in {r.element for r in recs} if cautions.ed_spread(e, recs, srcs))
    assert hits == ["Fe", "W"]


def _finalize_calc(tmp_path, calc):
    jd, src = tmp_path / f"job{calc}", tmp_path / f"src{calc}"
    src.mkdir()
    shutil.copytree(_merged(src), jd / "merged")
    job = _job(100)
    job.inp.calc = calc
    finalize_job(job, [Chunk("j1", 1, 100, 5)], jd, {"srim-studio": "0.1.0", "srim": "2013"})
    return (jd / "methods.txt").read_text(encoding="utf-8").strip().split("\n\n")


def test_methods_txt_has_caution_paragraph_for_full_cascade(tmp_path):
    kp, fc = _finalize_calc(tmp_path, 1), _finalize_calc(tmp_path, 2)
    assert kp[0] == fc[0]                                    # 論文の 1 文（コピーするところ）は変えない
    assert not any(p.startswith("Caution:") for p in kp)
    assert fc[1] == cautions.FC_DPA_EN and fc[2].startswith("References:")


def test_calc_mode_caution_shows_with_full_cascade(app_window):
    app = app_window
    b, cid = _calc_page(app)
    b.setInspectorShown(False)
    click(app, find(app, "calc.moreSettings"))                        # 右の欄のモード一覧を開く
    assert find(app, "calc.modeList").isVisible()
    assert not find(app, "calcView.modeCaution").isVisible() and not find(app, "calc.mode.2.caution").isVisible()
    click(app, find(app, "calc.mode.2"))
    process(300)
    assert b.ws.calcs[cid].calc == 2
    for name in ("calcView.modeCaution", "calc.mode.2.caution"):     # 計算の画面の ① と、右の欄のモード一覧
        t = find(app, name)
        assert t.isVisible() and t.property("text") == "注意：" + cautions.fc_mode_text(), name


def test_ed_caution_hidden_for_o_and_given_for_w(app_window):
    b = _o_atom(app_window)
    assert not find(app_window, "ed.caution").isVisible()
    assert b.edSpreadNote("O") == "" and "51〜95.9 eV" in b.edSpreadNote("W")
