"""ビームの 1 行入力の読み取り（core/beamtext.py）。"""
import pytest

from srim_studio.core.beamtext import NAMES_JA, BeamLine, BeamLineError, parse_beam_line
from srim_studio.core.elements import SYMBOLS


@pytest.mark.parametrize("text, expected", [
    ("Si 3 MeV", BeamLine("Si", 3000.0)),
    ("He+ 1.5MeV", BeamLine("He", 1500.0, charge=1)),
    ("Fe 6.4 MeV 3+", BeamLine("Fe", 6400.0, charge=3)),
    ("Au 10 MeV 45°", BeamLine("Au", 10000.0, angle_deg=45.0)),
    ("3 MeV Si", BeamLine("Si", 3000.0)),                              # 順番は自由
    ("Fe3+ 6.4MeV", BeamLine("Fe", 6400.0, charge=3)),
    ("He++ 2 MeV", BeamLine("He", 2000.0, charge=2)),
    ("He2+ 2 MeV", BeamLine("He", 2000.0, charge=2)),
    ("Fe +3 6.4 MeV", BeamLine("Fe", 6400.0, charge=3)),
    ("He+ 1MeV", BeamLine("He", 1000.0, charge=1)),                     # 「+ 1」を価数と取り違えない
    ("He+1MeV", BeamLine("He", 1000.0, charge=1)),
    ("Fe+3 6.4 MeV", BeamLine("Fe", 6400.0, charge=3)),
    ("Fe 6.4 MeV q=3", BeamLine("Fe", 6400.0, charge=3)),
    ("Fe 6.4 MeV 3価", BeamLine("Fe", 6400.0, charge=3)),
    ("Au, 10 MeV, 45 deg", BeamLine("Au", 10000.0, angle_deg=45.0)),
    ("Au 10 MeV 7度", BeamLine("Au", 10000.0, angle_deg=7.0)),
    ("Au 10 MeV 入射角 7.5", BeamLine("Au", 10000.0, angle_deg=7.5)),
    ("Au 10 MeV θ=0", BeamLine("Au", 10000.0, angle_deg=0.0)),
    ("Si3+ 3 MeV 60°", BeamLine("Si", 3000.0, charge=3, angle_deg=60.0)),
    ("4He+ 1.5 MeV", BeamLine("He", 1500.0, charge=1, mass_number=4)),
    ("Si-28 3 MeV", BeamLine("Si", 3000.0, mass_number=28)),
])
def test_examples(text, expected):
    assert parse_beam_line(text) == expected


@pytest.mark.parametrize("text, keV", [
    ("Si 500 eV", 0.5), ("Si 500eV", 0.5), ("Si 200 keV", 200.0), ("Si 3 MeV", 3000.0), ("Si 1.2 GeV", 1200000.0),
    ("Si 3 mev", 3000.0), ("Si 3 MEV", 3000.0), ("Si 3 Mev", 3000.0), ("Si 200 KeV", 200.0), ("Si 1 gev", 1e6),
    ("Si 1.005 MeV", 1005.0), ("Si 0.1 MeV", 100.0), ("Si .5 MeV", 500.0), ("Si 6.4e3 keV", 6400.0),
    ("Si 3MeV", 3000.0), ("Si3MeV", 3000.0), ("3MeVSi", 3000.0),
])
def test_units_and_case(text, keV):
    assert parse_beam_line(text).energy_keV == keV          # Decimal で掛けるので == で比べられる


@pytest.mark.parametrize("text", ["Si 3 MeV", "  Si   3   MeV  ", "Si\t3\tMeV", "Si　3　MeV", "Si,3 MeV", "Si、3 MeV"])
def test_spaces_and_separators(text):
    assert parse_beam_line(text) == BeamLine("Si", 3000.0)


@pytest.mark.parametrize("text, expected", [
    ("Ｓｉ　３　ＭｅＶ", BeamLine("Si", 3000.0)),                          # 全角の英数字・空白
    ("Ｆｅ　６．４ＭｅＶ　３＋", BeamLine("Fe", 6400.0, charge=3)),
    ("Ｈｅ⁺ １．５ＭｅＶ", BeamLine("He", 1500.0, charge=1)),               # 上付きの ＋
    ("Fe³⁺ 6.4 MeV", BeamLine("Fe", 6400.0, charge=3)),
    ("⁴He 2 MeV", BeamLine("He", 2000.0, mass_number=4)),
    ("Au 10 MeV ４５°", BeamLine("Au", 10000.0, angle_deg=45.0)),
    ("Au 10 MeV 45º", BeamLine("Au", 10000.0, angle_deg=45.0)),           # º（序数の o）も度として
    ("Au 10 MeV 45˚", BeamLine("Au", 10000.0, angle_deg=45.0)),
    ("Au 10 MeV 45゜", BeamLine("Au", 10000.0, angle_deg=45.0)),          # 日本語入力の半濁点
    ("si 3 mev", BeamLine("Si", 3000.0)),                                 # 元素記号の大文字小文字
    ("AU 10 MeV", BeamLine("Au", 10000.0)),
    ("P 3 MeV", BeamLine("P", 3000.0)),                                   # 大文字の P はリン
])
def test_full_width_and_case(text, expected):
    assert parse_beam_line(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("ケイ素 3 MeV", BeamLine("Si", 3000.0)),
    ("ケイ素3MeV", BeamLine("Si", 3000.0)),
    ("珪素 3 MeV", BeamLine("Si", 3000.0)),
    ("シリコン 3 MeV", BeamLine("Si", 3000.0)),
    ("ｹｲ素 3 MeV", BeamLine("Si", 3000.0)),                               # 半角カナ
    ("鉄イオン 6.4 MeV 3価", BeamLine("Fe", 6400.0, charge=3)),
    ("金 10 MeV 45°", BeamLine("Au", 10000.0, angle_deg=45.0)),
    ("白金 1 MeV", BeamLine("Pt", 1000.0)),                               # 「金」より長い名前を先に
    ("水銀 1 MeV", BeamLine("Hg", 1000.0)),
    ("亜鉛 1 MeV", BeamLine("Zn", 1000.0)),
    ("ヘリウム 1.5 MeV 1+", BeamLine("He", 1500.0, charge=1)),
    ("陽子 3 MeV", BeamLine("H", 3000.0, charge=1)),
    ("α 5 MeV", BeamLine("He", 5000.0, charge=2)),
    ("alpha 5 MeV", BeamLine("He", 5000.0, charge=2)),
    ("proton 3 MeV", BeamLine("H", 3000.0, charge=1)),
])
def test_japanese_names_and_particles(text, expected):
    assert parse_beam_line(text) == expected


def test_every_symbol_has_a_japanese_name():
    assert set(NAMES_JA) == set(SYMBOLS)
    for sym, names in NAMES_JA.items():
        assert parse_beam_line(f"{names[0]} 1 MeV").ion == sym


@pytest.mark.parametrize("text, words", [
    ("", ["何も入っていません", "Si 3 MeV"]),
    ("   ", ["何も入っていません"]),
    ("Si", ["エネルギーがありません"]),
    ("3 MeV", ["イオン（元素）がありません"]),
    ("Si 3", ["「3」の単位がありません", "MeV"]),
    ("Si MeV", ["「MeV」の前に数がありません"]),
    ("Xx 3 MeV", ["「Xx」を元素として読めません"]),
    ("SiO2 3 MeV", ["「SiO」を元素として読めません", "1 つの元素"]),
    ("Si Au 3 MeV", ["イオンが 2 つあります", "「Si」", "「Au」"]),
    ("Si 3 MeV 5 MeV", ["エネルギーが 2 つあります", "「3 MeV」", "「5 MeV」"]),
    ("Fe 6 MeV 3+ 2+", ["価数が 2 つあります"]),
    ("Au 1 MeV 10° 20°", ["入射角が 2 つあります"]),
    ("Si 0 MeV", ["0 より大きく"]),
    ("Si 0+ 3 MeV", ["価数は 1 以上"]),
    ("H- 1 MeV", ["負の価数"]),
    ("Au 10 MeV/u", ["核子あたり"]),
    ("Si 3 MeV @", ["「@」を読めません"]),
    ("Si 1,500 keV", ["「1」の単位がありません"]),            # 桁区切りか小数点か分からない数は推測しない
    ("α 5 MeV 1+", ["価数は 2+", "「1+」"]),
    ("p 3 MeV", ["陽子かリンか"]),                         # 小文字の p は陽子の略記にもなるので決めつけない
])
def test_errors_are_clear_japanese(text, words):
    with pytest.raises(BeamLineError) as e:
        parse_beam_line(text)
    for w in words:
        assert w in str(e.value), (w, str(e.value))


def test_known_limits_ions():
    with pytest.raises(BeamLineError, match="Au はイオンに使えません"):
        parse_beam_line("Au 10 MeV", known={"Si", "O"})
    with pytest.raises(BeamLineError, match="金（Au）はイオンに使えません"):
        parse_beam_line("金 10 MeV", known={"Si", "O"})
    assert parse_beam_line("Si 3 MeV", known={"Si", "O"}).ion == "Si"
