"""ビームの文の解釈の結果と案内・実験条件・流れの段の名前・化学式のエラーが辞書を通る。"""
import pytest

from srim_studio import i18n
from srim_studio.core import beamtext, elements, experiment, flow
from srim_studio.core.beamtext import BeamLineError, parse_beam_line
from srim_studio.core.elements import FormulaError, parse_formula
from srim_studio.core.experiment import Plan, parse_quantity, plan_errors
from srim_studio.core.flow import calc_flow

from i18n_residue_scan import has_japanese

# 日本語の入力を English の画面でも同じに読む（Review Focus 3）
READ_INPUTS = ["Si 3 MeV 45度", "陽子 1.5 MeV", "Si 3 MeV 2+", "α 5 MeV", "ヘリウムイオン 3 MeV 入射角 30", "Fe 6.4 MeV 3価",
               "Au 10 MeV 45°", "He+ 1.5MeV", "４He ２ MeV", "珪素 3 MeV 価数=2", "Si、3 MeV。10 deg"]


def test_beamtext_reads_japanese_in_english(en):
    a, b = parse_beam_line("Si 3 MeV 45度"), parse_beam_line("陽子 1.5 MeV")
    assert (a.angle_deg, b.charge) == (45.0, 1)
    en_results = [parse_beam_line(s) for s in READ_INPUTS]
    i18n.set_language("ja")
    assert en_results == [parse_beam_line(s) for s in READ_INPUTS]


@pytest.mark.parametrize("text,ja,en_text", [
    ("", "何も入っていません（例：Si 3 MeV）", "Nothing entered (e.g. Si 3 MeV)"),
    ("Si Au 3 MeV", "イオンが 2 つあります（「Si」と「Au」）", "More than one ion given (“Si” and “Au”)"),
    ("Si 3 MeV 5 MeV", "エネルギーが 2 つあります（「3 MeV」と「5 MeV」）", "More than one energy given (“3 MeV” and “5 MeV”)"),
    ("Fe 6 MeV 3+ 2+", "価数が 2 つあります（「3+」と「2+」）", "More than one charge state given (“3+” and “2+”)"),
    ("Au 1 MeV 10° 20°", "入射角が 2 つあります（「10°」と「20°」）", "More than one incident angle given (“10°” and “20°”)"),
    ("Au 10 MeV/u", "核子あたり（MeV/u）は使えません。イオン全体のエネルギーで入れてください",
     "Energy per nucleon (MeV/u) is not supported. Enter the energy of the whole ion."),
    ("Si 0+ 3 MeV", "価数は 1 以上の整数にしてください（例：3+）", "The charge state must be an integer of 1 or more (e.g. 3+)."),
    ("Si MeV", "「MeV」の前に数がありません（例：3 MeV）", "There is no number before “MeV” (e.g. 3 MeV)."),
    ("p 3 MeV", "「p」は陽子かリンか決められません（陽子は H+、リンは P）",
     "“p” could be a proton or phosphorus (use H+ for a proton, P for phosphorus)."),
    ("Xx 3 MeV", "「Xx」を元素として読めません", "“Xx” is not an element symbol"),
    ("SiO2 3 MeV", "「SiO」を元素として読めません（イオンは 1 つの元素で）", "“SiO” is not an element symbol (an ion is a single element)."),
    ("H- 1 MeV", "負の価数（H- など）は入れられません。価数は 1 以上です", "Negative charge states (such as H-) are not accepted. The charge state is 1 or more."),
    ("Si 3", "「3」の単位がありません（エネルギーなら MeV・keV、入射角なら °）", "“3” has no unit (MeV or keV for energy, ° for incident angle)."),
    ("Si 3 MeV @", "「@」を読めません（例：Si 3 MeV）", "Cannot read “@” (e.g. Si 3 MeV)."),
    ("3 MeV", "イオン（元素）がありません（例：Si 3 MeV）", "No ion (element) given (e.g. Si 3 MeV)."),
    ("Si", "エネルギーがありません（例：Si 3 MeV）", "No energy given (e.g. Si 3 MeV)."),
    ("Si 0 MeV", "エネルギーは 0 より大きくしてください", "The energy must be greater than 0."),
    ("α 5 MeV 1+", "αの価数は 2+ です（「1+」と合いません）", "The charge state of α is 2+ (it does not match “1+”)."),
])
def test_beamtext_errors_both_languages(text, ja, en_text):
    with pytest.raises(BeamLineError) as e:
        parse_beam_line(text)
    assert str(e.value).startswith(ja)
    i18n.set_language("en")
    with pytest.raises(BeamLineError) as e:
        parse_beam_line(text)
    assert str(e.value).startswith(en_text) and not has_japanese(str(e.value).replace("α", ""))


def test_beamtext_unusable_ion_english(en):
    with pytest.raises(BeamLineError) as e:
        parse_beam_line("金 10 MeV", known={"Si", "O"})
    assert str(e.value) == "金 (Au) cannot be used as an ion (it is not in the SRIM atomic data)."
    with pytest.raises(BeamLineError, match=r"^Au cannot be used as an ion"):
        parse_beam_line("Au 10 MeV", known={"Si", "O"})
    with pytest.raises(BeamLineError, match=r"^Mass number “0” must be 1 or more"):
        parse_beam_line("0Si 3 MeV")


def test_experiment_error_english(en):
    errs = plan_errors(Plan(current_uA=0, charge=0, area_cm2=-1, mode="time", time_s=0))
    assert errs["current_uA"].startswith("The beam current must be greater than 0")
    assert errs["charge"] == "The charge state must be an integer of 1 or more"
    assert errs["area_cm2"] == "The irradiation area must be greater than 0"
    assert errs["time_s"] == "The irradiation time must be greater than 0"
    assert plan_errors(Plan(mode="dpa", target_dpa=-1))["target_dpa"] == "The target dpa must be greater than 0"
    with pytest.raises(ValueError, match=r"^Enter a number \(e\.g\. 1, 0\.5, 1e16\)"):
        parse_quantity("")
    with pytest.raises(ValueError, match=r"^Cannot read this as a number"):
        parse_quantity("abc")


def test_experiment_error_japanese_unchanged():
    assert plan_errors(Plan(current_uA=0))["current_uA"] == "ビーム電流は 0 より大きい値にしてください"
    with pytest.raises(ValueError, match="数値を入れてください（例 1、0.5、1e16）"):
        parse_quantity("")
    with pytest.raises(ValueError, match=r"数値として読めません（例 1、0.5、1e16、1\.0×10\^16）"):
        parse_quantity("abc")


FLOW_ARGS = dict(plan=Plan(0.20, 2, 1.0), flux=6.2415e11, time_s=16021.8, phi=1e16, vac_mean_per_A=0.0248,
                 region_label="Plateau", density=2.65, mean_mass=20.03, n=7.968e22, dpa_mean=0.31)


def test_flow_stage_names_english(en):
    f = calc_flow(**FLOW_ARGS)
    names = {n.id: n.name for n in f["nodes"]}
    assert names["I"] == "Beam current" and names["flux"] == "Particle flux" and names["phi"] == "Fluence"
    assert names["vac"] == "SRIM vacancies" and names["n"] == "Atomic dens."
    assert not any("Dose" in v for v in names.values())
    e = {x.id: x for x in f["edges"]}
    assert e["rho-n"].note == "M = 20.03 g/mol (average per atom)"
    assert e["vac-vac_cm"].note == "Plateau average" and (names["dpa"], f["nodes"][-1].unit) == ("Mean dpa", "Plateau")
    assert e["flux-phi"].note == "4 h 27 min"


def test_flow_answer_box_short_region(en):
    """dpa の箱だけ短い範囲の名前。矢印の下は元の名前のまま。日本語は箱も矢印も元の名前。"""
    from srim_studio.core.analysis import KINDS, region_name
    from srim_studio.core.flow import short_region
    def box_and_edge(kind):
        f = calc_flow(**{**FLOW_ARGS, "region_label": region_name(kind)})
        return f["nodes"][-1].name, f["nodes"][-1].unit, next(e.note for e in f["edges"] if e.id == "vac-vac_cm")
    assert box_and_edge("damage_layer") == ("Mean dpa", "Damaged layer", "Whole damaged layer average")
    assert box_and_edge("indent") == ("Mean dpa", "Plastic zone", "Indentation plastic zone average")
    assert short_region("Custom 1") == "Custom 1"
    i18n.set_language("ja")
    assert [short_region(region_name(k)) for k in KINDS] == [region_name(k) for k in KINDS]
    assert box_and_edge("damage_layer") == ("dpa", "損傷層の全体 平均", "損傷層の全体 の平均")


def test_flow_stage_names_follow_language_after_import():
    assert {n.id: n.name for n in calc_flow(**FLOW_ARGS)["nodes"]}["flux"] == "粒子フラックス"
    i18n.set_language("en")
    assert {n.id: n.name for n in calc_flow(**FLOW_ARGS)["nodes"]}["flux"] == "Particle flux"
    assert set(flow.STAGE_KEY) == {"I", "flux", "phi", "vac", "vac_cm", "rho", "n"}


@pytest.mark.parametrize("s,ja,en_text", [
    ("", "化学式が空です。", "The chemical formula is empty."),
    ("al2o3", "化学式に解釈できない文字があります: 'a'（元素記号は大文字始まり、例: Al2O3）",
     "The chemical formula contains a character that cannot be read: 'a' (element symbols start with a capital letter, e.g. Al2O3)"),
    ("Xx2", "未知の元素記号です: 'Xx'", "Unknown element symbol: 'Xx'"),
    ("Al2O)", "閉じ括弧に対応する開き括弧がありません。", "A closing parenthesis has no matching opening parenthesis."),
    ("2Al", "数字の位置が不正です（元素記号の後ろに付けてください）。", "A number is in the wrong place (put it after an element symbol)."),
    ("(Al2O3", "開き括弧が閉じられていません。", "An opening parenthesis is not closed."),
])
def test_formula_errors_both_languages(s, ja, en_text):
    with pytest.raises(FormulaError) as e:
        parse_formula(s)
    assert str(e.value) == ja
    i18n.set_language("en")
    with pytest.raises(FormulaError) as e:
        parse_formula(s)
    assert str(e.value) == en_text
