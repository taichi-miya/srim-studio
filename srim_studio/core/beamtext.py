"""ビームの 1 行入力（「Si 3 MeV」「He+ 1.5MeV」「Fe 6.4 MeV 3+」「Au 10 MeV 45°」）を読む。Qt に依存しない。

読むもの：イオン（元素記号・日本語の元素名・質量数つき「4He」「Si-28」）、エネルギー（eV・keV・MeV・GeV、大文字小文字は問わない）、
価数（「3+」「Fe3+」「He++」「q=3」「3価」）、入射角（「45°」「45 deg」「45度」「入射角 45」）。順番は自由。
全角の数字・記号・空白は NFKC でそろえる。読めない部分・重なった値・単位のない数は推測せず、日本語の一言で止める。
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from srim_studio import i18n

from .elements import SYMBOLS

# 日本語の元素名（別の書き方も）。1 行入力のためだけ
NAMES_JA: dict[str, tuple[str, ...]] = {
    "H": ("水素",), "He": ("ヘリウム",), "Li": ("リチウム",), "Be": ("ベリリウム",), "B": ("ホウ素", "硼素"),  # i18n: keep 日本語入力の解釈
    "C": ("炭素",), "N": ("窒素",), "O": ("酸素",), "F": ("フッ素", "弗素"), "Ne": ("ネオン",),  # i18n: keep 日本語入力の解釈
    "Na": ("ナトリウム",), "Mg": ("マグネシウム",), "Al": ("アルミニウム", "アルミ"),  # i18n: keep 日本語入力の解釈
    "Si": ("ケイ素", "珪素", "硅素", "シリコン"), "P": ("リン", "燐"), "S": ("硫黄",), "Cl": ("塩素",),  # i18n: keep 日本語入力の解釈
    "Ar": ("アルゴン",), "K": ("カリウム",), "Ca": ("カルシウム",), "Sc": ("スカンジウム",), "Ti": ("チタン",),  # i18n: keep 日本語入力の解釈
    "V": ("バナジウム",), "Cr": ("クロム",), "Mn": ("マンガン",), "Fe": ("鉄",), "Co": ("コバルト",),  # i18n: keep 日本語入力の解釈
    "Ni": ("ニッケル",), "Cu": ("銅",), "Zn": ("亜鉛",), "Ga": ("ガリウム",), "Ge": ("ゲルマニウム",),  # i18n: keep 日本語入力の解釈
    "As": ("ヒ素", "砒素"), "Se": ("セレン",), "Br": ("臭素",), "Kr": ("クリプトン",), "Rb": ("ルビジウム",),  # i18n: keep 日本語入力の解釈
    "Sr": ("ストロンチウム",), "Y": ("イットリウム",), "Zr": ("ジルコニウム",), "Nb": ("ニオブ",),  # i18n: keep 日本語入力の解釈
    "Mo": ("モリブデン",), "Tc": ("テクネチウム",), "Ru": ("ルテニウム",), "Rh": ("ロジウム",),  # i18n: keep 日本語入力の解釈
    "Pd": ("パラジウム",), "Ag": ("銀",), "Cd": ("カドミウム",), "In": ("インジウム",), "Sn": ("スズ", "錫"),  # i18n: keep 日本語入力の解釈
    "Sb": ("アンチモン",), "Te": ("テルル",), "I": ("ヨウ素", "沃素"), "Xe": ("キセノン",), "Cs": ("セシウム",),  # i18n: keep 日本語入力の解釈
    "Ba": ("バリウム",), "La": ("ランタン",), "Ce": ("セリウム",), "Pr": ("プラセオジム",), "Nd": ("ネオジム",),  # i18n: keep 日本語入力の解釈
    "Pm": ("プロメチウム",), "Sm": ("サマリウム",), "Eu": ("ユウロピウム",), "Gd": ("ガドリニウム",),  # i18n: keep 日本語入力の解釈
    "Tb": ("テルビウム",), "Dy": ("ジスプロシウム",), "Ho": ("ホルミウム",), "Er": ("エルビウム",),  # i18n: keep 日本語入力の解釈
    "Tm": ("ツリウム",), "Yb": ("イッテルビウム",), "Lu": ("ルテチウム",), "Hf": ("ハフニウム",),  # i18n: keep 日本語入力の解釈
    "Ta": ("タンタル",), "W": ("タングステン",), "Re": ("レニウム",), "Os": ("オスミウム",),  # i18n: keep 日本語入力の解釈
    "Ir": ("イリジウム",), "Pt": ("白金", "プラチナ"), "Au": ("金",), "Hg": ("水銀",), "Tl": ("タリウム",),  # i18n: keep 日本語入力の解釈
    "Pb": ("鉛",), "Bi": ("ビスマス",), "Po": ("ポロニウム",), "At": ("アスタチン",), "Rn": ("ラドン",),  # i18n: keep 日本語入力の解釈
    "Fr": ("フランシウム",), "Ra": ("ラジウム",), "Ac": ("アクチニウム",), "Th": ("トリウム",),  # i18n: keep 日本語入力の解釈
    "Pa": ("プロトアクチニウム",), "U": ("ウラン",), "Np": ("ネプツニウム",), "Pu": ("プルトニウム",),  # i18n: keep 日本語入力の解釈
    "Am": ("アメリシウム",), "Cm": ("キュリウム",), "Bk": ("バークリウム",), "Cf": ("カリホルニウム",),  # i18n: keep 日本語入力の解釈
    "Es": ("アインスタイニウム",), "Fm": ("フェルミウム",), "Md": ("メンデレビウム",), "No": ("ノーベリウム",),  # i18n: keep 日本語入力の解釈
    "Lr": ("ローレンシウム",), "Rf": ("ラザホージウム",), "Db": ("ドブニウム",), "Sg": ("シーボーギウム",),  # i18n: keep 日本語入力の解釈
    "Bh": ("ボーリウム",), "Hs": ("ハッシウム",), "Mt": ("マイトネリウム",), "Ds": ("ダームスタチウム",),  # i18n: keep 日本語入力の解釈
    "Rg": ("レントゲニウム",), "Cn": ("コペルニシウム",), "Nh": ("ニホニウム",), "Fl": ("フレロビウム",),  # i18n: keep 日本語入力の解釈
    "Mc": ("モスコビウム",), "Lv": ("リバモリウム",), "Ts": ("テネシン",), "Og": ("オガネソン",),  # i18n: keep 日本語入力の解釈
}
# 粒子の呼び名：元素と、決まっている価数
PARTICLES: dict[str, tuple[str, int]] = {"陽子": ("H", 1), "proton": ("H", 1), "α": ("He", 2), "アルファ": ("He", 2),  # i18n: keep 日本語入力の解釈
                                         "alpha": ("He", 2)}

UNIT_KEV = {"ev": Decimal("0.001"), "kev": Decimal(1), "mev": Decimal(1000), "gev": Decimal(1000000)}

_NUM = r"(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?"
_SEP = re.compile(r"[\s,;、。]+")
_NAME_ALT = "|".join(sorted({re.escape(n) for ns in NAMES_JA.values() for n in ns} | {re.escape(p) for p in PARTICLES
                                                                                    if not p.isascii()},
                            key=len, reverse=True))
# 試す順：角度（前置き）→ エネルギー → 角度（単位つき）→ 価数 → 元素。最初に合ったものを取る
_ANGLE_PRE = re.compile(rf"(?:入射角|角度|傾き|θ|(?i:tilt|angle))\s*[=:]?\s*({_NUM})\s*(?:°|(?i:deg(?:rees?)?)(?![A-Za-z])|度)?")  # i18n: keep 日本語入力の解釈
_ENERGY = re.compile(rf"({_NUM})\s*((?i:[kmg]?ev))(?![a-z])")
_PER_U = re.compile(r"\s*/\s*(?i:u|amu|a|n|nucleon)(?![A-Za-z])")
_ANGLE = re.compile(rf"({_NUM})\s*(?:°|(?i:deg(?:rees?)?)(?![A-Za-z])|度)")  # i18n: keep 日本語入力の解釈
_CHARGES = [
    re.compile(r"(?:価数|(?i:q|charge))\s*[=:]?\s*(\d+)\s*\+?(?![\d.])"),  # i18n: keep 日本語入力の解釈
    re.compile(r"(\d+)\s*価"),  # i18n: keep 日本語入力の解釈
    re.compile(r"(\d+)\s*\+(?![\d.])"),
    re.compile(r"\+(\d+)(?![\d.]|\s*(?i:[kmg]?ev|deg)|\s*[°度])"),  # i18n: keep 日本語入力の解釈
    re.compile(r"(\++)"),
]
_NEGATIVE = re.compile(r"\d*\s*-(?![\d])")
_JA_ELEMENT = re.compile(rf"({_NAME_ALT})(?:イオン)?")  # i18n: keep 日本語入力の解釈
_LATIN_ELEMENT = re.compile(r"(?:(\d{1,3})-?)?([A-Za-z]+)(?:-(\d{1,3})(?![\d.]))?")    # 質量数は「4He」「Si-28」（空白なし）
_STRAY_NUM = re.compile(_NUM)

EXAMPLES = "例：Si 3 MeV・He+ 1.5MeV・Au 10 MeV 45°"   # i18n: keep ja の案内の例の行（beam.line.empty の ja と同じ。English は辞書の文）


class BeamLineError(ValueError):
    """1 行入力を読めないときの例外（メッセージは今の言語の一言。保存はしない）。"""


@dataclass(frozen=True)
class BeamLine:
    ion: str
    energy_keV: float
    charge: int | None = None        # 書いたときだけ（陽子・α は決まった価数）
    angle_deg: float | None = None   # 書いたときだけ
    mass_number: int | None = None   # 「4He」「Si-28」と書いたときだけ


def normalize(text: str) -> str:
    """全角・上付き・度の記号のゆれをそろえる。NFKC で別の字になる度の記号（º→o、˚・゜→結合文字）は先に ° にする。"""
    s = re.sub("[º˚∘゜]", "°", text)  # i18n: keep 日本語入力の解釈
    s = unicodedata.normalize("NFKC", s)
    return re.sub("[‐-―−]", "-", s)


def _symbol(word: str, symbols: Collection[str]) -> str | None:
    for w in (word, word.capitalize()):
        if w in symbols:
            return w
    return None


def _number(txt: str) -> Decimal:
    try:
        return Decimal(txt)
    except InvalidOperation:          # 正規表現で数の形にしているので、ここには来ない
        raise BeamLineError(i18n.t("beamtext.err.not_number", txt=txt)) from None


def parse_beam_line(text: str, known: Collection[str] = SYMBOLS) -> BeamLine:
    """1 行を読み、BeamLine を返す。読めなければ BeamLineError（今の言語の一言）。known はイオンに使える元素記号。"""
    s = normalize(text).strip()
    if not s:
        raise BeamLineError(i18n.t("beamtext.err.empty"))
    ion = mass_number = charge = angle = energy = None
    seen = {}      # 重なりの知らせ用に、最初に読んだ書き方を覚える

    def once(key: str, raw: str):
        if key in seen:
            raise BeamLineError(i18n.t("beamtext.err.twice", label=i18n.t(f"beamtext.label.{key}"), first=seen[key], second=raw))
        seen[key] = raw

    pos = 0
    while pos < len(s):
        m = _SEP.match(s, pos)
        if m:
            pos = m.end()
            continue
        if (m := _ANGLE_PRE.match(s, pos)):
            once("angle", m.group(0).strip())
            angle = float(_number(m.group(1)))
        elif (m := _ENERGY.match(s, pos)):
            if _PER_U.match(s, m.end()):
                raise BeamLineError(i18n.t("beamtext.err.per_nucleon"))
            once("energy", m.group(0).strip())
            energy = _number(m.group(1)) * UNIT_KEV[m.group(2).lower()]      # Decimal のまま掛ける（1.005 MeV＝1005 keV ちょうど）
        elif (m := _ANGLE.match(s, pos)):
            once("angle", m.group(0).strip())
            angle = float(_number(m.group(1)))
        elif (m := next((mm for rx in _CHARGES if (mm := rx.match(s, pos))), None)):
            g = m.group(1)
            q = len(g) if g.startswith("+") else int(g)
            once("charge", m.group(0).strip())
            if q < 1:
                raise BeamLineError(i18n.t("beamtext.err.charge_min"))
            charge = q
        elif (m := _JA_ELEMENT.match(s, pos)):
            name = m.group(1)
            once("ion", name)
            if name in PARTICLES:
                ion, q = PARTICLES[name]
                seen["particle"] = q
            else:
                ion = next(sym for sym, ns in NAMES_JA.items() if name in ns)
            if ion not in known:
                raise BeamLineError(i18n.t("beamtext.err.ion_unusable_named", name=name, symbol=ion))
        elif (m := _LATIN_ELEMENT.match(s, pos)):
            word, iso = m.group(2), m.group(1) or m.group(3)
            if word.lower() in PARTICLES:
                once("ion", m.group(0))
                ion, q = PARTICLES[word.lower()]
                seen["particle"] = q
            elif word.lower() in UNIT_KEV:
                raise BeamLineError(i18n.t("beamtext.err.no_number_before", word=word))
            elif word == "p":            # 小文字の p は陽子の略記にも使うので、リン（P）と決めつけない
                raise BeamLineError(i18n.t("beamtext.err.p_ambiguous"))
            elif (sym := _symbol(word, SYMBOLS)) is None:
                raise BeamLineError(i18n.t("beamtext.err.not_element_long" if len(word) > 2 else "beamtext.err.not_element", word=word))
            elif sym not in known:
                raise BeamLineError(i18n.t("beamtext.err.ion_unusable", symbol=sym))
            else:
                once("ion", m.group(0))
                ion = sym
            if iso is not None:
                mass_number = int(iso)
                if mass_number < 1:
                    raise BeamLineError(i18n.t("beamtext.err.mass_min", iso=iso))
        elif _NEGATIVE.match(s, pos):
            raise BeamLineError(i18n.t("beamtext.err.negative"))
        elif (m := _STRAY_NUM.match(s, pos)):
            raise BeamLineError(i18n.t("beamtext.err.no_unit", num=m.group(0)))
        else:
            raise BeamLineError(i18n.t("beamtext.err.unreadable", rest=s[pos:].split()[0]))
        pos = m.end()

    if ion is None:
        raise BeamLineError(i18n.t("beamtext.err.no_ion"))
    if energy is None:
        raise BeamLineError(i18n.t("beamtext.err.no_energy"))
    if not energy > 0:
        raise BeamLineError(i18n.t("beamtext.err.energy_positive"))
    if charge is None and "particle" in seen:
        charge = seen["particle"]
    elif charge is not None and "particle" in seen and charge != seen["particle"]:
        raise BeamLineError(i18n.t("beamtext.err.charge_mismatch", ion=seen["ion"], q=seen["particle"], given=seen["charge"]))
    return BeamLine(ion, float(energy), charge, angle, mass_number)
