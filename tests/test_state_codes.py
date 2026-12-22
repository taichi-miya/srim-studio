"""計算の状態：判定・並べ替えは言語に依らないコード、文字は表示だけ。"""
from test_app_sequence import make
from test_ui_shell import app_window, find_all, open_app, process  # noqa: F401

from srim_studio import i18n
from srim_studio.core.workspace import STATE_CODES


def test_codes_have_labels():
    for lang in ("ja", "en"):
        cat = i18n.catalog(lang)
        assert all(cat.get("calc.state." + c) for c in (*STATE_CODES, "degrader")), lang


def test_rows_carry_state_code(backend_fake):
    b = backend_fake
    ids = make(b, [1000, 2000])
    b.seq.addToSequence(ids)
    b.ws.calcs[ids[1]].state = "failed"
    b._refresh()
    rows = {b.calcs.row(i)["id"]: b.calcs.row(i) for i in range(b.calcs.count)}
    assert rows[ids[0]]["stateCode"] == "not_estimated" and rows[ids[0]]["state"] == "未見積もり"
    assert rows[ids[1]]["stateCode"] == "failed" and rows[ids[1]]["state"] == "失敗"
    seq_rows = [r for g in b.seq.info["groups"] for r in g["rows"]]
    assert [r["stateCode"] for r in seq_rows] == ["not_estimated", "failed"]


def test_state_sort_uses_codes(backend_fake):
    b = backend_fake
    ids = make(b, [1000, 2000, 3000])
    b.seq.addToSequence(ids)
    b.ws.calcs[ids[0]].state = "done"
    b.ws.calcs[ids[1]].state = "running"
    b.setSort("calc", "state")
    b._refresh()
    codes = [b.calcs.row(i)["stateCode"] for i in range(b.calcs.count)]
    assert codes == ["running", "not_estimated", "done"]


def test_state_code_role_reaches_delegate(backend_fake):
    b = backend_fake
    ids = make(b, [1000])
    b.ws.calcs[ids[0]].state = "failed"
    b._refresh()
    m = b.calcs
    role = next(k for k, v in m.roleNames().items() if v == b"stateCode")
    assert m.data(m.index(0), role) == "failed"


def test_failed_calc_row_is_accented_in_strip(app_window):
    b = app_window.backend
    ids = make(b, [1000, 2000])
    b.seq.addToSequence(ids)
    b.ws.calcs[ids[0]].state = "failed"
    b._refresh()
    b.step = 3            # 部品棚（ExplorerStrip）が計算を並べる段
    b.setExplorerView("details")
    process(300)
    def accent(cid):   # 詳細表示の行（subtrailingAccent を持つ方）
        vals = [it.property("subtrailingAccent") for it in find_all(app_window, "row." + cid)]
        return [v for v in vals if v is not None]
    assert accent(ids[0]) == [True]
    assert accent(ids[1]) == [False]
