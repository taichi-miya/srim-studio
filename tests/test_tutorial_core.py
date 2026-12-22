"""チュートリアルの中身（Qt 非依存）：条件の式、記録（版 2・版 1 からの移り）、章と確認問題の定義（設計 TM00_CS02 T1・T11）、
例題から計算した答え、採点（整数・小数・指数・全角・桁区切り）、目印、同梱の例題、試し撃ちの突き抜け（T6）。"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import srim_studio
from srim_studio.tutorial import answers, cond, content, lint
from srim_studio.tutorial.progress import TutorialStore

ROOT = Path(__file__).resolve().parents[1]

# 設計（TM00_CS02 §11.1）の例題 A の値。答えは例題から core の関数で計算し、相対 0.5 % 以内で一致すること
DESIGN = {
    "rp_um": 1.471, "drp_um": 0.126, "vac_kp": 2118, "vac_fc": 2701, "fc_kp_ratio": 1.27, "fc_kp_dpa_ratio": 1.29,
    "n_atoms": 9.642e22, "peak_vac": 0.3500, "peak_depth_um": 1.45, "peak_dpa": 3.63, "damage_end_um": 1.70,
    "layer_vac": 0.1246, "layer_dpa": 1.29, "layer_dpa_pf": 1.292e-16, "peak_band_lo_um": 1.14, "peak_band_hi_um": 1.56,
    "h_max_um": 0.34, "strict_um": 0.202, "safe_um": 0.17, "pillar_ratio": 99.3, "hemi_dpa": 1.03, "simple_dpa": 0.43, "flux": 3.121e12,
    "phi_need": 7.74e15, "time_s": 2480, "rp3_um": 1.849, "mean_mass": 20.05, "flux_no_charge": 6.24e12,
    "n_formula_unit": 4.82e22, "layer_dpa_formula_n": 2.58,
}


def test_worktree_code_is_imported():
    assert Path(srim_studio.__file__).resolve().parents[1] == ROOT


# ---- 条件の式 ----
@pytest.mark.parametrize("text,expected", [
    ("practice.layers[0].thickness_um == 2.0 ± 0.0005", True),
    ("practice.layers[0].thickness_um == 1.5 ± 0.0005", False),
    ("analysis.phi == 1e16 ± 0.5%", True),
    ("analysis.phi == 1.006e16 ± 0.5%", False),
    ("ui.inspector.focus == [\"density\", 0]", True),
    ("{\"peak\", \"damage_layer\"} ⊆ analysis.regions_visited", True),
    ("\"3C\" in practice.pick.phase", True),
    ("\"6H\" in practice.pick.phase", False),
    ("practice.selected == [practice.si.id]", True),
    ("ev.calc_mode == 1 and practice.calc.mode == 1", False),
    ("practice.missing.deeper == none", True),
    ("(analysis.phi > 1e15) and (practice.calc.mode != 2)", True),
])
def test_condition_reader(text, expected):
    st = {"practice": {"layers": [{"thickness_um": 2.0}], "calc": {"mode": 1}, "pick": {"phase": "β-SiC（3C、CVD）"},
                       "selected": ["b1"], "si": {"id": "b1"}},
          "analysis": {"phi": 1.0e16, "regions_visited": ["peak", "damage_layer"]}, "ev": {},
          "ui": {"inspector": {"focus": ["density", 0]}}}
    assert cond.check(text, st) is expected


@pytest.mark.parametrize("bad", ["a ==", "a == (1", "__import__('os')", "a ;; b", "a == 1 extra"])
def test_condition_reader_rejects_bad_text(bad):
    with pytest.raises(cond.CondError):
        cond.parse(bad)


# ---- 中身（T1・T11） ----
def test_content_is_consistent():
    c = content.load()
    v = answers.compute()
    assert lint.problems(c, v) == []
    assert c.version == "2026.12-2"
    assert len(c.quizzes) == 13 and [len(c.quiz_ids(x)) for x in "1234"] == [2, 2, 3, 6]
    assert 50 <= c.minutes() <= 56                                      # 約 53 分（本人の回答 4）
    assert [c.chapter(x)["title"] for x in "1234"] == ["材料の設定", "ビームの設定", "計算", "結果の分析"]
    assert [c.chapter(x)["badge"] for x in "1234"] == ["crystal", "ion", "split", "graph"]
    assert c.opening["title"] == "一緒に SiC に Si を打つ計算をしてみましょう"


def test_every_operate_step_has_checks_and_titles_are_concrete():
    c = content.load()
    for ch in c.chapters:
        for s in ch["steps"]:
            if s["kind"] == "operate":
                assert s["checks"] and all(ck["cond"] for ck in s["checks"]), s["id"]
                if s["id"] != "3-10":                                     # 待つ段だけは「いま〜しています」
                    assert s["title"].endswith(("しょう", "しょう。")), s["id"]   # 「〜しましょう」の形で、何をするかを書く
            if s["kind"] in ("read", "operate"):
                assert s["body"], s["id"]


def test_forbidden_words_and_terms_are_caught():
    c = content.load()
    bad = json.loads(json.dumps(c.chapters))
    bad[0]["steps"][1]["body"] += "先輩が組んだバッチ。乱数の種 4242。フォイル。"
    bad[0]["steps"][0]["body"] += "K-P で計算します。"
    probs = lint.problems(content.Content(c.version, c.opening, bad, c.quizzes, c.anchors))
    text = "\n".join(probs)
    for w in ("先輩", "乱数の種", "フォイル"):
        assert f"使わない言葉「{w}」" in text
    assert "「K-P」は 3-2 で初めて説明します" in text
    raw = (ROOT / "srim_studio" / "tutorial" / "locales" / "ja" / "chapters.json").read_text(encoding="utf-8")
    assert "シード（乱数の種）" in raw and "先輩" not in raw and "フォイル" not in raw and "らの要約" not in raw


def test_footnotes_match_marks_and_have_doi():
    c = content.load()
    marks = 0
    for ch in c.chapters:
        for s in ch["steps"]:
            assert lint.footnote_problems(s["id"], s) == []
            marks += len(s.get("notes", []))
    assert marks >= 12
    s = c.step("4-9")
    assert {n["doi"] for n in s["notes"]} >= {"10.1016/j.fusengdes.2011.03.073", "10.1016/j.jnucmat.2024.155013"}
    assert "Kasada R" in s["notes"][0]["text"] and "Geng D" in s["notes"][2]["text"]
    broken = dict(s, body=s["body"] + "****")
    assert lint.footnote_problems("x", broken)


def test_tutorial_4_10_points_at_both_pie_limits():
    """本人の決定（2026-12-15・案 C）：4-10 は図の 2 本の線（実線 t/5・破線 t/8.4）を指す。Q4-5 の答えは t/5 のまま。"""
    c, v = content.load(), answers.compute()
    s = c.step("4-10")
    body = content.render(s["body"], v)
    assert "2 本" in s["title"] and "実線" in body and "破線" in body
    assert "h ≦ t/5" in body and "h ≦ t/8.4" in body and "0.34 µm（実線）" in body and "0.20 µm（破線）" in body
    assert "R ＝ 3a***" in s["body"] and "こちらで計算" in s["body"]      # 3a は Geng、8.4 への換算はこちら
    assert any("t/8.4" in x for x in s["look"])
    geng = next(n for n in s["notes"] if n["mark"] == "***")
    assert "Sec. 2・式 14・Fig. 1" in geng["text"]
    q = c.quizzes["Q4-5"]["parts"][0]
    assert q["answer"] == "h_max_um" and any(m["value"] == "strict_um" for m in q["mistakes"])
    assert content.check_part(q, "0.34", v)["ok"]


def test_density_and_trace_texts_follow_the_decisions():
    c = content.load()
    more = c.step("1-3")["more"]
    for v in ("2.65", "2.20", "2.33", "2.92"):                        # 本人の回答 7：SiO2 の例
        assert v in more
    assert "結晶の形・作り方・非晶質かどうか" in c.step("1-3")["body"]
    body = c.step("1-8")["body"]                                       # 本人の回答 8：アプリの決まりのとおり
    assert "1 at% 以下" in body and "母相" in body and "入れないことが多い" not in body


def test_anchors_exist_in_qml():
    """章で使う目印は全部 anchors.json にあり、その objectName を QML のどこかが名乗っている（作り直しで消えたら赤くなる）。"""
    c = content.load()
    qml = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "srim_studio" / "qml").rglob("*.qml"))
    used = set()
    for ch in c.chapters:
        for s in ch["steps"]:
            for v in [s] + s.get("variants", []):
                used |= {content.anchor_parts(a)[0] for a in v.get("anchors", [])}
    assert used <= set(c.anchors)
    for name in sorted(used):
        on = c.anchors[name]["objectName"] + "|" + c.anchors[name].get("alt", "")
        frags = [f for f in re.split(r"\{[^}]*\}|(?<=\.)\d+(?=\.|$)|\|", on) if f and len(f) >= 2]
        for f in frags:
            cands = ['"' + f, f + '"', '"' + f.rsplit(".", 1)[0] + "."]
            cands += ['+ "' + f[len(p):] for p in ("param", "usage") if f.startswith(p)]     # prefix + "Candidate." の形
            assert any(x in qml for x in cands), f"{name}: objectName {on} を名乗る QML がない（{f}）"


# ---- 答え ----
@pytest.mark.parametrize("key", sorted(DESIGN))
def test_answers_match_design_values(key):
    v = answers.compute()[key]
    d = DESIGN[key]
    mant = f"{d:.6g}".split("e")[0]
    dec = len(mant.split(".")[1]) if "." in mant else 0
    exp = int(f"{d:.6g}".split("e")[1]) if "e" in f"{d:.6g}" else 0
    assert v == pytest.approx(d, rel=0.005, abs=0.5 * 10 ** (exp - dec))


# ---- 採点（T4：整数・小数・指数・全角・桁区切り） ----
def part(qid, i=0):
    return content.load().quizzes[qid]["parts"][i]


@pytest.mark.parametrize("text,value", [
    ("1", 1.0), ("0.34", 0.34), (".5", 0.5), ("2,480", 2480.0), ("9.6e22", 9.6e22), ("9.6E22", 9.6e22),
    ("9.6×10^22", 9.6e22), ("9.6x10^22", 9.6e22), ("9.6 × 10²²", 9.6e22), ("１", 1.0), ("０．３４", 0.34),
    ("1 µm", 1.0), ("41 分", 41.0), ("4 倍", 4.0),
])
def test_number_parser_accepts_common_forms(text, value):
    assert content.parse_number(text) == pytest.approx(value)


def test_unreadable_number_says_how_to_write():
    r = content.check_part(part("Q4-5"), "abc", answers.compute())
    assert not r["ok"] and "1、0.34、9.6e22" in r["error"]


@pytest.mark.parametrize("qid,text", [("Q3-3", "4"), ("Q3-3", "４"), ("Q4-5", "0.34"), ("Q4-5", ".34"), ("Q4-1", "9.64e22"),
                                       ("Q4-1", "9.64×10^22"), ("Q4-1", "9.64 × 10²²"), ("Q4-4", "41"), ("Q4-4", "41 分"),
                                       ("Q2-2", "36"), ("Q2-2", "36 分"), ("Q4-3", "3.12e12")])
def test_integer_and_other_forms_are_graded_right(qid, text):
    assert content.check_part(part(qid), text, answers.compute())["ok"]


@pytest.mark.parametrize("qid,text,word", [
    ("Q4-1", "4.82e22", "式量"), ("Q4-2", "1.29e-8", "掛け忘れ"), ("Q4-3", "6.24e12", "価数"), ("Q4-3", "3.12e18", "µA"),
    ("Q4-4", "15", "ピーク"), ("Q4-4", "21 分", "価数"), ("Q4-5", "0.17", "安全側"), ("Q4-5", "0.20", "破線"), ("Q3-3", "2", "1／√N"),
    ("Q2-2", "25", "割ります"),
])
def test_common_mistakes_get_their_own_feedback(qid, text, word):
    r = content.check_part(part(qid), text, answers.compute())
    assert not r["ok"] and word in r["feedback"], r


def test_choice_and_multi_feedback():
    v = answers.compute()
    r = content.check_part(part("Q1-1"), [0, 1, 2, 3, 4, 5], v)
    assert not r["ok"] and "第 2 章" in r["feedback"]
    r = content.check_part(part("Q1-1"), [0, 1], v)
    assert not r["ok"] and "残っています" in r["feedback"]
    assert content.check_part(part("Q1-1"), [4, 3, 2, 1, 0], v)["ok"]
    assert content.check_part(part("Q1-2"), -1, v)["error"]


def test_quiz_answers_accept_rounded_display():
    v = answers.compute()
    c = content.load()
    for qid, q in c.quizzes.items():
        for p in q["parts"]:
            if p["type"] == "number":
                shown = content.render(p["display"], v).replace(" × 10^", "e")
                assert content.check_part(p, shown, v)["ok"], (qid, shown)
            elif p["type"] == "duration":
                assert content.check_part(p, content.render(p["display"], v), v)["ok"], qid
            elif p["type"] == "choice":
                assert content.check_part(p, p["answer"], v)["ok"]
            else:
                assert content.check_part(p, p["answer"], v)["ok"]


# ---- 記録（版 2・版 1 からの移り） ----
def test_store_roundtrip_and_broken_json(tmp_path):
    p = tmp_path / "tutorial.json"
    s = TutorialStore(p, "v2")
    s.set_first_answer("later")
    s.start_chapter("1", "1-1")
    s.step_done("1", "1-2", True)
    s.quiz("1", "Q1-1").update(tries=2, solved=True, solution_viewed=True)
    s.data["certificate"]["name"] = "試験 太郎"
    s.save({"1": {"done": 3, "total": 10}})
    t = TutorialStore(p, "v2")
    assert t.first_answer == "later" and t.delegated_steps("1") == ["1-2"]
    assert t.quiz("1", "Q1-1")["solution_viewed"] and t.data["certificate"]["name"] == "試験 太郎"
    assert json.loads(p.read_text(encoding="utf-8"))["chapters"]["1"]["ring"] == {"done": 3, "total": 10}
    p.write_text("{壊れた", encoding="utf-8")
    u = TutorialStore(p, "v2")
    assert u.first_answer is None and (tmp_path / "tutorial.json.bak").exists() and "退避" in u.notice


@pytest.mark.parametrize("old_cert", [True, False])
def test_migration_from_v1(tmp_path, old_cert):
    """版 1（バッジ 1 つ）→ 版 2：章は全部「まだ」、旧版の認定は history に残る。初回の答え・修了証の名前は引き継ぐ。"""
    p = tmp_path / "tutorial.json"
    v1 = {"version": 1, "content_version": "2026.12-1", "first_launch": {"answer": "accepted", "at": "2026-12-12T09:00:00"},
          "dot": False, "chapters": {"1": {"state": "done", "step": "", "stamp_at": "2026-12-12", "steps": {}, "quiz": {}},
                                     "2": {"state": "in_progress", "step": "2.3", "steps": {}, "quiz": {}}},
          "badge": {"issued_at": "2026-12-12" if old_cert else None, "history": []},
          "certificate": {"name": "試験 太郎", "affiliation": ""}}
    p.write_text(json.dumps(v1, ensure_ascii=False), encoding="utf-8")
    s = TutorialStore(p, "2026.12-2")
    assert all(s.chapter(c)["state"] == "not_started" and s.chapter(c)["badge"]["earned_at"] is None for c in "1234")
    assert s.first_answer == "accepted" and s.data["certificate"]["name"] == "試験 太郎"
    hist = s.data["certification"]["history"]
    assert (hist == [{"issued_at": "2026-12-12", "content_version": "2026.12-1", "kind": "旧版（バッジ 1 つ）"}]) is old_cert
    assert s.data["certification"]["issued_at"] is None and "新しくなりました" in s.notice
    s.save()
    assert json.loads(p.read_text(encoding="utf-8"))["version"] == 2


def test_badges_rings_and_certification(tmp_path):
    s = TutorialStore(tmp_path / "t.json", "v2")
    s.start_chapter("1", "1-1")
    s.step_done("1", "1-2", True)
    s.step_done("1", "1-3", False)
    s.quiz("1", "Q1-1")["solved"] = True
    r = s.ring("1", ["1-1", "1-2", "1-3"], ["Q1-1", "Q1-2"])
    assert r == {"done": 2, "total": 5, "delegated": 1}             # 代わりにやった段は輪に数えない
    assert not s.finish_chapter("1", ["Q1-1", "Q1-2"])              # 代わりにやった段と、解けていない問が残る
    s.step_done("1", "1-2", False)
    s.quiz("1", "Q1-2")["solved"] = True
    assert s.try_badge("1", ["Q1-1", "Q1-2"]) and s.chapter("1")["badge"]["earned_at"]
    s.reset_chapter("1")
    assert s.chapter("1")["badge"]["earned_at"] and s.chapter("1")["state"] == "not_started"   # もらった日は消さない
    for c in "234":
        s.chapter(c)["badge"]["earned_at"] = "2026-12-14"
    assert s.try_certify("0.1.0") and s.data["certification"]["issued_at"]
    assert not s.try_certify("0.1.0")


# ---- 同梱の例題 ----
def test_bundled_examples_inputs_and_size():
    ex = ROOT / "srim_studio" / "tutorial" / "examples"
    a = ex / "A_si3000_sic2um"
    for key, n, calc in (("kp", 10000, 1), ("fc", 1000, 2)):
        r = json.loads((a / key / "recipe.json").read_text(encoding="utf-8"))
        t = r["trim_input"]
        assert t["beam"]["symbol"] == "Si" and t["beam"]["energy_keV"] == 3000.0 and t["beam"]["mass"] == 27.977
        ly = t["layers"][0]
        assert ly["width_A"] == 20000.0 and ly["density"] == 3.21
        atoms = {x["symbol"]: x for x in ly["atoms"]}
        assert (atoms["Si"]["e_d"], atoms["C"]["e_d"]) == (35.0, 21.0)
        assert t["n_ions"] == n and t["calc"] == calc and t["seed"] == 1
    b = ex / "B_he3000_kasada18_f82h"
    exb = json.loads((b / "example.json").read_text(encoding="utf-8"))
    assert exb["preset_id"] == "kasada-18" and exb["thickness_um"] == 6.0
    size = sum(f.stat().st_size for f in ex.rglob("*") if f.is_file())
    assert size < 5e6
    assert not any(p.suffix.lower() in (".exe", ".dll", ".ocx") or p.name.upper() == "ATOMDATA" for p in ex.rglob("*"))


def test_no_network_in_tutorial_code():
    files = list((ROOT / "srim_studio" / "tutorial").glob("*.py")) + [ROOT / "srim_studio" / "app" / "tour_ctl.py"] + \
        list((ROOT / "srim_studio" / "qml" / "tutorial").glob("*"))
    for f in files:
        s = f.read_text(encoding="utf-8")
        for bad in ("urllib", "requests", "http.client", "QNetwork", "XMLHttpRequest", "socket", "openUrl", "_open_url"):
            assert bad not in s, f"{f.name}: {bad}"


# ---- 試し撃ちの突き抜け（T6） ----
def _preview(tmp_path, thick_um, with_tdata=True):
    from srim_studio.core.preview import build_preview
    from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput
    fx = ROOT / "tests" / "fixtures" / "preview"
    d = tmp_path / f"pv{thick_um}{with_tdata}"
    d.mkdir()
    thin = thick_um < 1.0
    (d / "RANGE_3D.txt").write_bytes((fx / ("RANGE_3D_thin.txt" if thin else "RANGE_3D.txt")).read_bytes())
    (d / "COLLISON.txt").write_bytes((fx / "COLLISON.txt").read_bytes())
    if with_tdata:
        (d / "TDATA.txt").write_bytes((fx / ("TDATA_thin.txt" if thin else "TDATA.txt")).read_bytes())
    si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
    o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
    inp = TrimInput(Beam("Si", 14, 27.977, 3000.0), [Layer("SiO2", thick_um * 1e4, 2.65, [si, o])], 30, calc=1, seed=4243)
    return build_preview(d, inp)


def test_preview_marks_transmitted_paths(tmp_path):
    full = _preview(tmp_path, 3.0)
    assert all(p.fate == "stopped" for p in full.paths if p.ion in {1, 2, 3}) or full.transmitted == 0
    thin = _preview(tmp_path, 0.5)
    fates = [p.fate for p in thin.paths]
    if thin.transmitted:
        assert "transmitted" in fates and thin.counted
    assert all(f in ("stopped", "transmitted", "backscattered") for f in fates)
    no_tdata = _preview(tmp_path, 0.5, with_tdata=False)
    assert not no_tdata.counted


def test_badge_and_callout_contrast_in_every_palette():
    """22 の配色 × 明暗：バッジの弧（強調色）・まだの輪郭（弱い色）と地は 3:1 以上、図柄と塗り（accentText か text）は 3:1 以上、
    吹き出しの文字は 4.5:1 以上（設計 §6.3・T5）。"""
    from test_ui_palettes import PAL_JS, _ratio
    theme = (ROOT / "srim_studio" / "qml" / "Theme" / "Theme.qml").read_text(encoding="utf-8")
    std = {}
    for mode in ("light", "dark"):
        block = re.search(rf'"{mode}": \{{(.*?)\}}', theme, re.S).group(1)
        std[mode] = dict(re.findall(r'"(\w+)": "(#[0-9A-Fa-f]{6})"', block))
    sets = json.loads(re.search(r"var sets = (\{.*?\n\});", PAL_JS.read_text(encoding="utf-8"), re.S).group(1))
    sets["cherenkov"] = std
    assert len(sets) == 22
    for pid, s in sets.items():
        for mode in ("light", "dark"):
            p = s[mode]
            card = p["surfaceRaised"] if mode == "dark" else p["surface"]
            for face in (card, p["bg"]):
                assert _ratio(p["accent"], face) >= 3.0, (pid, mode, "accent")
                assert _ratio(p["textMuted"], face) >= 3.0, (pid, mode, "textMuted")
            motif = max(_ratio(p["accentText"], p["accent"]), _ratio(p["text"], p["accent"]))   # GymBadge は 3:1 に足りなければ text
            assert motif >= 3.0, (pid, mode, "motif")
            assert _ratio(p["text"], card) >= 4.5 and _ratio(p["textMuted"], card) >= 4.5, (pid, mode)
            assert _ratio(p["success"], card) >= 3.0 and _ratio(p["danger"], card) >= 3.0, (pid, mode, "quiz colours")
