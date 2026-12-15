import math
import re
import shutil
from pathlib import Path

import numpy as np
import pytest

from srim_studio.core.merge import MergeError, merge_events, merge_file, merge_job, merge_lateral, pooled_moments
from srim_studio.core.srimtxt import is_table_row, parse_table, read_total_ions

FIX = Path(__file__).parent / "fixtures"
DIR_A, DIR_B = FIX / "chunkA", FIX / "chunkB"


def _read(p):
    return p.read_text(encoding="utf-8")  # 普遍改行: CRLF は \n になる


A_VAC, B_VAC = _read(DIR_A / "VACANCY.txt"), _read(DIR_B / "VACANCY.txt")
A_RNG, B_RNG = _read(DIR_A / "RANGE.txt"), _read(DIR_B / "RANGE.txt")
MU_A, MU_B = 204.3e2, 210.1e2  # フィクスチャの Ion Average Range [A]


def test_weighted_mean_rows():
    out = merge_file([A_VAC, B_VAC], [100, 300])
    t = parse_table(out)
    a = parse_table(A_VAC)
    b = parse_table(B_VAC)
    np.testing.assert_allclose(t[:, 1:], (100 * a[:, 1:] + 300 * b[:, 1:]) / 400, rtol=1e-4)
    np.testing.assert_allclose(t[:, 0], a[:, 0], rtol=1e-4)


def test_total_ions_summed():
    assert read_total_ions(merge_file([A_VAC, B_VAC], [100, 300])) == 400.0


def test_structure_kept_and_plain_exponent():
    out = merge_file([A_VAC, B_VAC], [100, 300]).splitlines()
    src = A_VAC.splitlines()
    assert len(out) == len(src)
    assert [l for l in out if not is_table_row(l)][:15] == [l for l in src if not is_table_row(l)][:15]
    row = next(l for l in out if is_table_row(l))
    assert re.fullmatch(r"(\s+-?\d\.\d{4}E[+-]\d{2})+", row)


def test_output_is_crlf():
    out = merge_file([A_VAC, B_VAC], [100, 300])
    assert out.endswith("\r\n")
    assert "\n" not in out.replace("\r\n", "")


def test_vacancies_weighted_fixed_one_decimal():
    out = merge_file([A_VAC, B_VAC], [100, 300])
    assert "Total Target Vacancies     = 1530.0 /Ion" in out  # (100*1620+300*1500)/400


def test_identical_chunks_give_same_table():
    np.testing.assert_allclose(parse_table(merge_file([A_VAC, A_VAC], [100, 100])), parse_table(A_VAC), rtol=1e-4)


def test_pooled_moments():
    m, s = pooled_moments([100, 300], [10.0, 14.0], [2.0, 2.0])
    assert m == pytest.approx(13.0)
    assert s == pytest.approx(math.sqrt((100 * (4 + 100) + 300 * (4 + 196)) / 400 - 169))


def test_range_header_merged():
    out = merge_file([A_RNG, B_RNG], [100, 300])
    assert read_total_ions(out) == 400.0
    m = re.search(r"Ion Average Range =\s*(\S+) A\s+Straggling =\s*(\S+) A", out)
    assert float(m.group(1)) == pytest.approx((100 * MU_A + 300 * MU_B) / 400, rel=1e-4)
    _, sd = pooled_moments([100, 300], [MU_A, MU_B], [192.7e1, 185.4e1])
    assert float(m.group(2)) == pytest.approx(sd, rel=1e-4)


def test_range_lateral_radial_and_counts_and_moments():
    out = merge_file([A_RNG, B_RNG], [100, 300])
    m = re.search(r"Ion Lateral Range =\s*(\S+) A\s+Straggling =\s*(\S+) A", out)
    assert float(m.group(1)) == pytest.approx((100 * 187.2e1 + 300 * 190.8e1) / 400, rel=1e-4)
    m = re.search(r"Ion Radial  Range =\s*(\S+) A\s+Straggling =\s*(\S+) A", out)
    assert float(m.group(1)) == pytest.approx((100 * 295.4e1 + 300 * 301.6e1) / 400, rel=1e-4)
    assert "Transmitted Ions =2;  Backscattered Ions =4" in out  # 空欄は 0 扱い
    skew = re.search(r"Range Skewne- =\s*(\S+).*\(averaged over runs\)\r?$", out, re.M)
    assert float(skew.group(1)) == pytest.approx((100 * -1.6390 + 300 * -1.5120) / 400, abs=1e-4)
    kurt = re.search(r"Range Kurtosis =\s*(\S+).*\(averaged over runs\)\r?$", out, re.M)
    assert float(kurt.group(1)) == pytest.approx((100 * 8.3442 + 300 * 7.9001) / 400, abs=1e-4)



def test_line_count_mismatch_raises():
    with pytest.raises(MergeError):
        merge_file([A_VAC, A_VAC + "extra\r\n"], [100, 100])


def test_depth_mismatch_raises():
    with pytest.raises(MergeError):
        merge_file([A_VAC, A_VAC.replace("300010.E-03", "300020.E-03", 1)], [100, 100])


def test_table_row_in_only_one_chunk_raises():
    with pytest.raises(MergeError):
        merge_file([A_VAC, A_VAC.replace("3099.33E-06  1355.15E-05", "n/a")], [100, 100])


def test_merge_job_writes_files(tmp_path):
    names = merge_job([DIR_A, DIR_B], [100, 300], tmp_path)
    assert sorted(names) == ["RANGE.txt", "VACANCY.txt"]
    out = (tmp_path / "VACANCY.txt").read_bytes().decode("ascii")
    assert read_total_ions(out) == 400.0 and "\r\n" in out


def test_merge_job_missing_file_raises(tmp_path):
    dirB = tmp_path / "B"
    dirB.mkdir()
    shutil.copy(DIR_B / "VACANCY.txt", dirB / "VACANCY.txt")
    with pytest.raises(MergeError, match="RANGE.txt"):
        merge_job([DIR_A, dirB], [100, 300], tmp_path / "out")


def test_merge_job_events_and_tdata(tmp_path):
    for name, ev in (("A", "EXYZ.txt"), ("B", "EXYZ.txt")):
        d = tmp_path / name
        d.mkdir()
        (d / ev).write_text("head\r\n0000001  x\r\n0000002  y\r\n", newline="")
        (d / "TDATA.txt").write_text(f"tdata {name}\r\n", newline="")
    names = merge_job([tmp_path / "A", tmp_path / "B"], [2, 2], tmp_path / "out")
    assert sorted(names) == ["EXYZ.txt", "TDATA.txt"]
    td = (tmp_path / "out" / "TDATA.txt").read_text()
    assert td.splitlines() == ["(merged by SRIM Studio: 4 ions in 2 runs)", "tdata A"]
    col = (tmp_path / "out" / "EXYZ.txt").read_text()
    assert [l.split()[0] for l in col.splitlines()] == ["head", "0000001", "0000002", "0000003", "0000004"]


EV1 = "Header line\r\n  Ion  Data\r\n    1  Si  10.0\r\n    2  Si  20.0\r\n"
EV2 = "Header line\r\n  Ion  Data\r\n    1  Si  30.0\r\n    2  Si  40.0\r\n"


def test_merge_events_renumbers():
    out = merge_events([EV1, EV2], [2, 2])
    lines = out.splitlines()
    assert lines[:2] == ["Header line", "  Ion  Data"]  # 先頭ファイルのヘッダーのみ
    data = [l.split() for l in lines[2:]]
    assert [d[0] for d in data] == ["1", "2", "3", "4"]
    assert [d[2] for d in data] == ["10.0", "20.0", "30.0", "40.0"]
    assert out.endswith("\r\n")


def test_merge_events_offsets_accumulate():
    out = merge_events([EV1, EV2, EV2], [2, 3, 1])
    assert [l.split()[0] for l in out.splitlines()[2:]] == ["1", "2", "3", "4", "6", "7"]


# ---- レビュー指摘 C1 / I2 / I3 / I4 / I5 ----
def _drop_block(text):
    lines = text.splitlines()
    i = next(k for k, l in enumerate(lines) if l.startswith(" Transmitted Ions ="))
    return "\r\n".join(lines[:i] + lines[i + 3:]) + "\r\n"


def test_zero_count_block_dropped_when_all_chunks_have_none():
    a = _drop_block(A_RNG)
    out = merge_file([a, a], [100, 100])
    assert "Transmitted Ions" not in out and "These are not included" not in out
    assert len(out.splitlines()) == len(A_RNG.splitlines()) - 3


def test_count_block_in_only_one_chunk_is_merged_and_reinserted():
    out = merge_file([A_RNG, _drop_block(B_RNG)], [100, 300])  # A: Backscattered=1 のブロックあり、B: なし
    lines = out.splitlines()
    assert lines.index(" Transmitted Ions =;  Backscattered Ions =1") == A_RNG.splitlines().index(
        " Transmitted Ions =;  Backscattered Ions =1")
    assert " (These are not included in Skewne- and Kurtosis below.)" in lines
    out2 = merge_file([_drop_block(A_RNG), B_RNG], [100, 300])  # B 側だけ（透過 2・後方散乱 3）
    assert "Transmitted Ions =2;  Backscattered Ions =3" in out2


LAT = _read(FIX / "lateral" / "LATERAL.txt")
DEPTHS = ["5400010.E-03", "5700010.E-03", "6000010.E-03", "6300010.E-03", "6600010.E-03"]


def _lat(total, rows, avg=None):
    lines = LAT.split("\n")
    head = lines[: next(k for k, l in enumerate(lines) if l.startswith("------------ ")) + 1]
    text = "\n".join(head).replace("Total Ions calculated =30000.00", f"Total Ions calculated ={total:.2f}")
    if avg:
        text = text.replace("204347.E-01", avg)
    body = "\n".join(f"{d} " + " ".join(f"{v:.5E}" for v in r) + " " for d, r in zip(DEPTHS, rows))
    return text + "\n" + body + "\n"


def _rng(total, dist):
    head = f"header\n Total Ions calculated ={total:.2f}\n"
    return head + "\n".join(f"{d}  {x:.4E}  0.0000E+00" for d, x in zip(DEPTHS, dist)) + "\n"


def test_lateral_format_range_lines_are_merged_not_copied():
    b = LAT.replace("204347.E-01", "210000.E-01")
    out = merge_file([LAT, b], [30000, 30000])
    m = re.search(r"Ion Average Range =\s*(\S+) A\s+Straggling =\s*(\S+) A", out)
    assert float(m.group(1)) == pytest.approx((20434.7 + 21000.0) / 2, rel=1e-4)
    mu, sd = pooled_moments([1, 1], [20434.7, 21000.0], [1927.37, 1927.37])
    assert float(m.group(2)) == pytest.approx(sd, rel=1e-4)
    assert read_total_ions(out) == 60000.0


def test_labelled_line_with_unreadable_format_raises():
    bad = A_RNG.replace("Ion Lateral Range =   187.2E+01 A", "Ion Lateral Range =   n/a A")
    with pytest.raises(MergeError, match="チャンク 2"):
        merge_file([A_RNG, bad], [100, 100])


ROWS_A = [[2.0, 2.0, 4.0, 0.0], [0.0] * 4, [10.0, 12.0, 20.0, 4.0], [5.0, 5.0, 6.0, 0.0], [0.0] * 4]
ROWS_B = [[0.0] * 4, [0.0] * 4, [14.0, 17.0, 22.0, 2.0], [7.0, 7.0, 9.0, 0.0], [0.0] * 4]
DIST_A, DIST_B = [1.0, 0.0, 2.0, 3.0, 0.0], [0.0, 0.0, 1.0, 3.0, 0.0]


def test_lateral_per_bin_weights_rms_and_radial_sd():
    la, lb = _lat(30000, ROWS_A), _lat(10000, ROWS_B)
    out = merge_lateral([la, lb], [_rng(30000, DIST_A), _rng(10000, DIST_B)], [30000, 10000])
    t = parse_table(out)
    assert read_total_ions(out) == 40000.0
    np.testing.assert_allclose(t[0, 1:], ROWS_A[0], rtol=1e-4)  # イオンが片方にだけある深さ: 薄まらない
    np.testing.assert_array_equal(t[1, 1:], 0.0)  # どちらにもイオンなし (Σw = 0)
    for b, wa, wb in ((2, 2.0 * 30000, 1.0 * 10000), (3, 3.0 * 30000, 3.0 * 10000)):  # 3 番は両チャンクとも 1 イオン相当 (col2 == col3)
        w = np.array([wa, wb])
        ra, rb = ROWS_A[b], ROWS_B[b]
        for mi, si in ((0, 1), (2, 3)):
            mu = (w[0] * ra[mi] + w[1] * rb[mi]) / w.sum()
            assert t[b, 1 + mi] == pytest.approx(mu, rel=1e-4)
        rms = math.sqrt((w[0] * ra[1] ** 2 + w[1] * rb[1] ** 2) / w.sum())  # 射影 Straggling は RMS
        assert t[b, 2] == pytest.approx(rms, rel=1e-4)
        mu = (w[0] * ra[2] + w[1] * rb[2]) / w.sum()  # 動径は平均まわりの SD
        var = (w[0] * (ra[3] ** 2 + (ra[2] - mu) ** 2) + w[1] * (rb[3] ** 2 + (rb[2] - mu) ** 2)) / w.sum()
        assert t[b, 4] == pytest.approx(math.sqrt(var), rel=1e-4)


def test_lateral_depth_mismatch_with_range_raises():
    la, lb = _lat(30000, ROWS_A), _lat(10000, ROWS_B)
    bad = _rng(10000, DIST_B).replace("6000010.E-03", "6100010.E-03")   # 別のビン（6 桁の丸めの幅 5e-6 より大きいずれ）
    with pytest.raises(MergeError):
        merge_lateral([la, lb], [_rng(30000, DIST_A), bad], [30000, 10000])


def test_merge_job_lateral_uses_range(tmp_path):
    for name, tot, rows, dist in (("A", 30000, ROWS_A, DIST_A), ("B", 10000, ROWS_B, DIST_B)):
        d = tmp_path / name
        d.mkdir()
        (d / "LATERAL.txt").write_text(_lat(tot, rows), newline="")
        (d / "RANGE.txt").write_text(_rng(tot, dist), newline="")
    names = merge_job([tmp_path / "A", tmp_path / "B"], [30000, 10000], tmp_path / "out")
    assert sorted(names) == ["LATERAL.txt", "RANGE.txt"]
    t = parse_table((tmp_path / "out" / "LATERAL.txt").read_text())
    np.testing.assert_allclose(t[0, 1:], ROWS_A[0], rtol=1e-4)
    (tmp_path / "B" / "RANGE.txt").unlink()
    with pytest.raises(MergeError, match="RANGE.txt"):
        merge_job([tmp_path / "A", tmp_path / "B"], [30000, 10000], tmp_path / "out2")


def test_total_ions_must_match_given_ions():
    with pytest.raises(MergeError, match="チャンク 2"):
        merge_file([A_VAC, B_VAC], [100, 200])  # B_VAC は 300 イオン


def test_events_without_integer_ion_numbers_raise():
    bad = "Header line\r\n  Si  1  2\r\n  Si  3  4\r\n"
    with pytest.raises(MergeError, match="チャンク 2"):
        merge_events([EV1, bad], [2, 2])
    with pytest.raises(MergeError, match="チャンク 1"):
        merge_events([bad, EV1], [2, 2])


def _rms_of(n, sd):
    return math.sqrt(sum(a * s * s for a, s in zip(n, sd)) / sum(n))


def test_header_lateral_straggling_is_rms_but_average_and_radial_are_pooled():
    b = (B_RNG.replace("190.8E+01 A", "500.0E+01 A")   # 平均を大きく離して pooled と RMS を 1% 以上ずらす
         .replace("301.6E+01 A", "600.0E+01 A").replace("210.1E+02 A", "400.0E+02 A"))
    out = merge_file([A_RNG, b], [100, 300])
    n = [100, 300]
    lat = re.search(r"Ion Lateral Range =\s*(\S+) A\s+Straggling =\s*(\S+) A", out)
    sd_lat = [237.3e1, 241.9e1]
    pooled_lat = pooled_moments(n, [187.2e1, 500.0e1], sd_lat)[1]
    assert abs(pooled_lat / _rms_of(n, sd_lat) - 1) > 0.01
    assert float(lat.group(1)) == pytest.approx((100 * 187.2e1 + 300 * 500.0e1) / 400, rel=1e-4)
    assert float(lat.group(2)) == pytest.approx(_rms_of(n, sd_lat), rel=1e-4)
    assert float(lat.group(2)) != pytest.approx(pooled_lat, rel=1e-3)
    rad = re.search(r"Ion Radial  Range =\s*(\S+) A\s+Straggling =\s*(\S+) A", out)
    sd_rad = [161.2e1, 158.0e1]
    pooled_rad = pooled_moments(n, [295.4e1, 600.0e1], sd_rad)[1]
    assert abs(pooled_rad / _rms_of(n, sd_rad) - 1) > 0.01
    assert float(rad.group(2)) == pytest.approx(pooled_rad, rel=1e-4)
    assert float(rad.group(2)) != pytest.approx(_rms_of(n, sd_rad), rel=1e-3)
    avg = re.search(r"Ion Average Range =\s*(\S+) A\s+Straggling =\s*(\S+) A", out)
    sd_avg = [192.7e1, 185.4e1]
    pooled_avg = pooled_moments(n, [MU_A, 400.0e2], sd_avg)[1]
    assert abs(pooled_avg / _rms_of(n, sd_avg) - 1) > 0.01
    assert float(avg.group(2)) == pytest.approx(pooled_avg, rel=1e-4)


def test_lateral_file_header_lateral_line_uses_rms():
    # 実形式の LATERAL ヘッダー。チャンク b は Lateral 平均 1872.44→3000、Straggling 2372.87→2500
    b = LAT.replace("187244.E-02", "300000.E-02").replace("237287.E-02", "250000.E-02")
    out = merge_file([LAT, b], [30000, 30000])
    lat = re.search(r"Ion Lateral Range =\s*(\S+) A\s+Straggling =\s*(\S+) A", out)
    n, sd = [1, 1], [2372.87, 2500.0]
    pooled = pooled_moments(n, [1872.44, 3000.0], sd)[1]
    assert abs(pooled / _rms_of(n, sd) - 1) > 0.01
    assert float(lat.group(1)) == pytest.approx((1872.44 + 3000.0) / 2, rel=1e-4)
    assert float(lat.group(2)) == pytest.approx(_rms_of(n, sd), rel=1e-4)


# ---- 本物のイベントファイルの書式（Task 23。tests/fixtures/events は実出力から行を間引いたもの） ----
# BACKSCAT/TRANSMIT/TRIMOUT: 見出し 12 行のあと `T    2  2 .98E+04 ...`（1 文字目 S/B/T、イオン番号は 2〜6 文字目に右詰め）。
# 出ていくイオンが 1 つも無いチャンクは見出しだけになる。COLLISON: `300001328.57E+02...`（区切り ³ が CP932 では "3"、
# イオン番号は 2〜6 文字目の 5 桁ゼロ詰め）と、イオンごとの集計 `- For Ion 0000001:`（7 桁）。
EVX = FIX / "events"


def _ev(name):
    return (EVX / name).read_bytes().decode("latin-1")


def _stb_ions(text, letter):
    return [int(ln[1:6]) for ln in text.split("\r\n") if ln[:1] == letter]


def test_backscat_with_header_only_chunk():
    head = _ev("BACKSCAT_c3_header_only.txt")
    out = merge_events([_ev("BACKSCAT_c1.txt"), head, _ev("BACKSCAT_c1.txt")], [100, 100, 100], "BACKSCAT.txt")
    assert _stb_ions(out, "B") == [48, 80, 248, 280]
    assert out.split("\r\n")[:12] == head.replace("\r\n", "\n").split("\n")[:12]
    b = [ln for ln in out.split("\r\n") if ln.startswith("B")]
    assert b[2] == "B  248" + b[0][6:]                 # 欄の幅と残りの欄はそのまま


def test_all_header_only_chunks_give_the_header():
    head = _ev("TRANSMIT_fc_header_only.txt")
    out = merge_events([head] * 8, [250] * 8, "TRANSMIT.txt")
    assert out.split("\r\n")[:-1] == head.replace("\r\n", "\n").rstrip("\n").split("\n")


def test_transmit_and_trimout_renumber():
    t1, t2 = _ev("TRANSMIT_c1.txt"), _ev("TRANSMIT_c2.txt")
    out = merge_events([t1, t2], [100, 100], "TRANSMIT.txt")
    assert _stb_ions(out, "T") == _stb_ions(t1, "T") + [i + 100 for i in _stb_ions(t2, "T")]
    assert _stb_ions(out, "T")[-1] > 100
    tr = _ev("TRIMOUT_c1.txt")
    assert len(_stb_ions(merge_events([tr, tr], [100, 100], "TRIMOUT.txt"), "T")) == 6


def test_header_only_chunk_must_match_the_header():
    with pytest.raises(MergeError, match="チャンク 2"):
        merge_events([_ev("BACKSCAT_c1.txt"), _ev("TRANSMIT_fc_header_only.txt")], [100, 100], "BACKSCAT.txt")


def test_collison_full_cascade_renumbers_lines_and_summaries():
    c1, c2 = _ev("COLLISON_fc_c1.txt"), _ev("COLLISON_fc_c2.txt")
    out = merge_events([c1, c2], [250, 250], "COLLISON.txt").split("\r\n")
    ions = [int(ln[1:6]) for ln in out if re.match(r"^[3\xb3]\d{5}[3\xb3]", ln)]
    assert ions == [1, 1, 2, 2, 251, 251, 252, 252]
    assert [ln[:17] for ln in out if ln.startswith("- For Ion")] == [
        "- For Ion 0000001", "- For Ion 0000002", "- For Ion 0000251", "- For Ion 0000252"]
    data = [ln for ln in out if re.match(r"^[3\xb3]\d{5}[3\xb3]", ln)]
    assert data[4][6:] == next(ln for ln in c2.replace("\r\n", "\n").split("\n") if ln.startswith("300001"))[6:]
    assert sum(1 for ln in out if "COLLISION HISTORY" in ln) == 1       # 見出しは 1 回だけ


def test_merge_job_writes_trimout_as_events(tmp_path):
    for name in ("A", "B"):
        d = tmp_path / name
        d.mkdir()
        (d / "TRIMOUT.txt").write_bytes((EVX / "TRIMOUT_c1.txt").read_bytes())
    merge_job([tmp_path / "A", tmp_path / "B"], [100, 100], tmp_path / "out")
    out = (tmp_path / "out" / "TRIMOUT.txt").read_bytes().decode("latin-1")
    assert len(_stb_ions(out, "T")) == 6


# RANGE_3D・EXYZ：`0000001   1.0469E+02 ...`（7 桁ゼロ詰めのイオン番号）。SPUTTER：`S    4 14 ...`、見出しに計算の日時。
# COLLISON（イオン＋反跳）：カスケードごとに `... Ion Numb 00001=` の見出し、`U 00001 ...`（反跳の通し番号。イオン番号ではない）、
# `3     Summary of Above Cascade ==> ...`（先頭の "3" は区切りの ³）。条件は Ar 5 keV → SiO2 0.2 µm、Full cascade、2 × 20 イオン。

def test_range_3d_is_an_event_file_and_keeps_zero_padding():
    r1, r2 = _ev("RANGE_3D_c1.txt"), _ev("RANGE_3D_c2.txt")
    out = merge_events([r1, r2], [20, 20], "RANGE_3D.txt").split("\r\n")
    rows = [ln for ln in out if re.match(r"^\d{7}\s", ln)]
    assert [ln[:7] for ln in rows] == ["0000001", "0000002", "0000003", "0000021", "0000022", "0000023"]
    assert rows[3][7:] == next(ln for ln in r2.replace("\r\n", "\n").split("\n") if ln.startswith("0000001"))[7:]


def test_merge_job_routes_range_3d_to_events(tmp_path):
    for name, f in (("A", "RANGE_3D_c1.txt"), ("B", "RANGE_3D_c2.txt")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "RANGE_3D.txt").write_bytes((EVX / f).read_bytes())
    merge_job([tmp_path / "A", tmp_path / "B"], [20, 20], tmp_path / "out")
    text = (tmp_path / "out" / "RANGE_3D.txt").read_bytes().decode("latin-1")
    assert [ln[:7] for ln in text.split("\r\n") if re.match(r"^\d{7}\s", ln)][3:] == ["0000021", "0000022", "0000023"]


def test_exyz_renumbers_with_zero_padding():
    e = _ev("EXYZ_c1.txt")
    out = merge_events([e, e], [20, 20], "EXYZ.txt").split("\r\n")
    assert sorted({ln[:7] for ln in out if re.match(r"^\d{7}\s", ln)}) == ["0000001", "0000002", "0000021", "0000022"]


def test_sputter_header_with_different_time_is_accepted():
    s1 = _ev("SPUTTER_c1.txt")
    s2 = re.sub(r"Time= \d\d:\d\d:\d\d", "Time= 23:59:58", _ev("SPUTTER_c2.txt"))
    assert s1 != s2
    out = merge_events([s1, s2], [20, 20], "SPUTTER.txt")
    assert _stb_ions(out, "S") == _stb_ions(s1, "S") + [i + 20 for i in _stb_ions(s2, "S")]
    assert sum(1 for ln in out.split("\r\n") if "Calculation Date" in ln) == 1


def test_collison_with_recoils_renumbers_only_ion_numbers():
    c = _ev("COLLISON_recoils_c1.txt")
    out = merge_events([c, c], [20, 20], "COLLISON.txt").split("\r\n")
    assert [m.group(1) for ln in out if (m := re.search(r"Ion Numb (\d+)=", ln))] == ["00001"] * 3 + ["00021"] * 3
    summaries = [ln for ln in out if "Summary of Above Cascade" in ln]
    assert len(summaries) == 6 and all(ln.startswith("3 ") for ln in summaries)       # 区切りの "3" は番号ではない
    recoils = [ln[:7] for ln in out if ln.startswith("U ")]
    assert recoils[: len(recoils) // 2] == recoils[len(recoils) // 2:]                  # 反跳の通し番号はずらさない
    assert [ln[:6] for ln in out if re.match(r"^[3\xb3]\d{5}[3\xb3]", ln)] == ["300001"] * 3 + ["300021"] * 3


FC_VAC = [_read(FIX / "vacancy_fc" / f"VACANCY_c{i}.txt") for i in (1, 2)]  # 実 TRIM のフルカスケード出力（5 イオンずつ）


def test_full_cascade_header_per_ion_values_weighted():
    out = merge_file(FC_VAC, [5, 5], "VACANCY.txt")
    assert "Total Target Vacancies     = 1008.5 /Ion" in out
    assert "Total Target Displacements = 1026.5 /Ion" in out
    assert "Total Target Replacement Collisions = 18.5 /Ion" in out
    assert "Total Ions calculated =10.00" in out


def test_full_cascade_header_unreadable_chunk_fails():
    bad = FC_VAC[1].replace("Total Target Displacements = 1036 /Ion", "Total Target Displacements = ??? /Ion")
    with pytest.raises(MergeError, match="チャンク 2"):
        merge_file([FC_VAC[0], bad], [5, 5], "VACANCY.txt")


def test_full_cascade_header_label_mismatch_fails():
    bad = FC_VAC[1].replace("Total Target Displacements = 1036", "Total Target Vacancies     = 1036")
    with pytest.raises(MergeError, match="チャンク 2"):
        merge_file([FC_VAC[0], bad], [5, 5], "VACANCY.txt")


def test_merge_job_failure_leaves_no_partial_dest(tmp_path):
    """RANGE.txt は合算できても VACANCY.txt で失敗したら、dest も .tmp も残さない（deferred: Task 6）。"""
    dirB = tmp_path / "B"
    shutil.copytree(DIR_B, dirB)
    vac = (dirB / "VACANCY.txt").read_bytes().decode("latin-1")
    rows = [l for l in vac.splitlines() if re.match(r"\s*\d+\.?\d*E?[-+]?\d*\s+\S+E", l)]
    first = rows[0].split()[1]
    (dirB / "VACANCY.txt").write_bytes(vac.replace(first, "n/a", 1).encode("latin-1"))
    with pytest.raises(MergeError):
        merge_job([DIR_A, dirB], [100, 300], tmp_path / "out")
    assert not (tmp_path / "out").exists() and not (tmp_path / "out.tmp").exists()


# ---- 規則 7：ターゲット・ビームの違うチャンクは合算しない（deferred: Task 4） ----
# 出力の見出し（イオン・エネルギー・TARGET MATERIAL の塊・計算モード）と、チャンクの TRIM.IN（種とイオン数以外）を比べる。

def test_real_fixtures_with_same_target_still_merge():
    merge_file([A_VAC, B_VAC], [100, 300], "VACANCY.txt")
    merge_file([A_RNG, B_RNG], [100, 300], "RANGE.txt")
    merge_file(FC_VAC, [5, 5], "VACANCY.txt")
    merge_file([LAT, LAT], [30000, 30000], "LATERAL.txt")


@pytest.mark.parametrize("old, new, field", [
    ("Energy = 3000 keV", "Energy = 2000 keV", "エネルギー"),
    ("Ion    = Si   Energy", "Ion    = Ar   Energy", "イオン"),
    ("Si = 33.3 Atomic Percent = 46.7", "Si = 40.0 Atomic Percent = 55.1", "層 1 の Si"),
    ("Density = 7.967E22 atoms/cm3 = 2.65 g/cm3", "Density = 6.614E22 atoms/cm3 = 2.20 g/cm3", "層 1 の密度"),
    ("Layer Width =     3.E+04 A", "Layer Width =     2.E+04 A", "層 1 の厚さ"),
    ("Layer  1 : None", "Layer  1 : SiO2", "層 1 の名前"),
    ("made with Kinchin-Pease Estimates", "made with Full Cascades", "計算モード"),
])
def test_merge_file_refuses_different_target_or_beam(old, new, field):
    assert old in B_VAC
    with pytest.raises(MergeError, match=rf"VACANCY.txt: チャンク 2 の{field}がチャンク 1 と違います"):
        merge_file([A_VAC, B_VAC.replace(old, new, 1)], [100, 300], "VACANCY.txt")


def test_merge_file_refuses_extra_element_before_line_count_check():
    extra = "  Layer # 1-  O = 66.6 Atomic Percent = 53.2 Mass Percent\n  Layer # 1- Al = 1.0 Atomic Percent = 1.0 Mass Percent\n"
    b = B_VAC.replace("  Layer # 1-  O = 66.6 Atomic Percent = 53.2 Mass Percent\n", extra, 1)
    with pytest.raises(MergeError, match="チャンク 2 の層 1 の Alがチャンク 1 と違います"):
        merge_file([A_VAC, b], [100, 300], "VACANCY.txt")


def test_merge_file_refuses_different_trim_calc_title():
    bad = FC_VAC[1].replace("Ar(200 keV) ==> SiO2( 4000 A)", "Ar(300 keV) ==> SiO2( 4000 A)")
    with pytest.raises(MergeError, match="チャンク 2 の計算の見出しがチャンク 1 と違います"):
        merge_file([FC_VAC[0], bad], [5, 5], "VACANCY.txt")


def test_merge_lateral_refuses_different_target():
    la, lb = _lat(30000, ROWS_A), _lat(10000, ROWS_B).replace("Energy = 3000 keV", "Energy = 1000 keV")
    with pytest.raises(MergeError, match="LATERAL.txt: チャンク 2 のエネルギーがチャンク 1 と違います"):
        merge_lateral([la, lb], [_rng(30000, DIST_A), _rng(10000, DIST_B)], [30000, 10000])


from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput, write_trim_in  # noqa: E402


def _trim_in(n, seed, stoich_si=1 / 3, calc=1, energy=3000.0):
    si = TargetAtom("Si", 14, 28.0855, stoich_si, 37.0, 2.0, 4.7)
    o = TargetAtom("O", 8, 15.9994, 1 - stoich_si, 50.0, 3.0, 2.0)
    inp = TrimInput(Beam("Si", 14, 27.977, energy), [Layer("SiO2", 30000.0, 2.65, [si, o])], n, calc=calc, seed=seed)
    return write_trim_in(inp)


def _chunks_with_trim_in(tmp_path, ins):
    dirs = []
    for name, src, text in zip("AB", (DIR_A, DIR_B), ins):
        d = tmp_path / name
        shutil.copytree(src, d)
        (d / "TRIM.IN").write_bytes(text.encode("latin-1"))
        dirs.append(d)
    return dirs


def test_merge_job_trim_in_differing_only_in_seed_and_ions_merges(tmp_path):
    dirs = _chunks_with_trim_in(tmp_path, [_trim_in(100, 11), _trim_in(300, 12)])
    assert sorted(merge_job(dirs, [100, 300], tmp_path / "out")) == ["RANGE.txt", "VACANCY.txt"]


@pytest.mark.parametrize("kw, field", [
    ({"stoich_si": 0.334}, "Layer Layer Name"),            # 見出しでは 33.3 % のまま（丸めで見えない差）
    ({"calc": 2}, "Cascades"),
    ({"energy": 2000.0}, "Energy [keV]"),
])
def test_merge_job_refuses_different_trim_in(tmp_path, kw, field):
    dirs = _chunks_with_trim_in(tmp_path, [_trim_in(100, 11), _trim_in(300, 12, **kw)])
    with pytest.raises(MergeError, match=rf"TRIM.IN: チャンク 2 の「{re.escape(field)}.*」がチャンク 1 と違います"):
        merge_job(dirs, [100, 300], tmp_path / "out")
    assert not (tmp_path / "out").exists() and not (tmp_path / "out.tmp").exists()


def test_merge_job_refuses_mismatched_output_header_and_leaves_nothing(tmp_path):
    dirB = tmp_path / "B"
    shutil.copytree(DIR_B, dirB)
    vac = (dirB / "VACANCY.txt").read_bytes().decode("latin-1")
    (dirB / "VACANCY.txt").write_bytes(vac.replace("Energy = 3000 keV", "Energy = 2000 keV").encode("latin-1"))
    with pytest.raises(MergeError, match="エネルギー"):
        merge_job([DIR_A, dirB], [100, 300], tmp_path / "out")
    assert not (tmp_path / "out").exists() and not (tmp_path / "out.tmp").exists()


def test_lateral_accepts_six_vs_seven_digit_depths():
    """半端なビン幅では TRIM が RANGE.txt を 6 桁（122609.E-01）、LATERAL.txt を 7 桁（1226088.E-02）で書く。"""
    depths7 = [f"{round(12260.88 * (i + 1), 2) * 100:.0f}.E-02" for i in range(len(DEPTHS))]
    depths6 = [f"{float(d.replace('.E-02', '')) / 100:.6g}" for d in depths7]
    lat = _lat(30000, ROWS_A)
    for a, b in zip(DEPTHS, depths7):
        lat = lat.replace(f"\n{a} ", f"\n{b} ", 1)
    rng = "header\n Total Ions calculated =30000.00\n" + "\n".join(
        f"{d}  {x:.4E}  0.0000E+00" for d, x in zip(depths6, DIST_A)) + "\n"
    out = merge_lateral([lat, lat], [rng, rng], [30000, 30000])
    assert read_total_ions(out) == 60000.0
