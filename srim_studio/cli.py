"""コマンドライン: srim-studio [run <batch.json> | check]。引数なしは画面を開く。"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

from .core.batch import load_batch, to_job, validate_batch
from .core.config import config_dir, load_config, resolve_srim_dir, validate_work_dir
from .core.elements import load_atomdata
from .core.platform import check_srim_dir
from .core.messages import render
from .core.eta import batch_eta, job_seconds
from .core.scheduler import Runner, SchedulerError, resolve_conc, speed_key


def _srim_dir_or_report(args, cfg) -> Path | None:
    p = resolve_srim_dir(cfg, getattr(args, "srim_dir", None))
    if p is None:
        print("SRIM の場所が設定されていません。--srim-dir か環境変数 SRIM_STUDIO_SRIM_DIR で指定してください。")
        return None
    problems = check_srim_dir(p)
    for m in problems:
        print(m)
    return None if problems else p


def cmd_check(args) -> int:
    cfg = load_config()
    p = _srim_dir_or_report(args, cfg)
    if p is None:
        return 1
    print(f"SRIM: {p} は使えます。")
    work = Path(args.work_dir or cfg.work_dir) if (args.work_dir or cfg.work_dir) else None
    if work is None:
        print("作業フォルダが決められません。設定で作業フォルダを選んでください。")
        return 1
    problems = validate_work_dir(work)
    for m in problems:
        print(m)
    if not problems:
        print(f"作業フォルダ: {work} は使えます。")
    return 1 if problems else 0


def _fmt_sec(s: float) -> str:
    s = int(round(s))
    return f"{s // 3600}時間{s % 3600 // 60}分" if s >= 3600 else f"{s // 60}分{s % 60}秒"


def _report_no_draw(runner) -> None:
    if runner.no_draw_notice:
        print(runner.no_draw_notice)
    elif runner.no_draw_active:
        print("描画を止めて高速に計算します（結果が同じことはこの PC で確認済み）。")


def cmd_run(args) -> int:
    cfg = load_config()
    srim = _srim_dir_or_report(args, cfg)
    if srim is None:
        return 1
    try:
        specs = load_batch(args.batch)
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"バッチファイルを読めません: {e}")
        return 2
    if not specs:
        print("バッチにジョブがありません。")
        return 2
    atomdata = load_atomdata(srim / "Data" / "ATOMDATA")
    errs = validate_batch(specs, atomdata)
    if errs:
        print("\n".join(errs))
        return 2
    work = args.work_dir or cfg.work_dir
    problems = validate_work_dir(work) if work else ["作業フォルダが決められません。設定で作業フォルダを選んでください。"]
    if problems:
        for m in problems:
            print(m)
        return 1
    out_dir = Path(args.out_dir or cfg.out_dir)
    workers = args.workers or cfg.workers
    jobs = [to_job(s, atomdata) for s in specs]
    no_draw = cfg.no_draw and not getattr(args, "draw", False)
    runner = Runner(srim, Path(work), out_dir, workers, speeds_path=config_dir() / "speeds.json", no_draw=no_draw)
    try:
        if args.estimate_only:
            print("見積もっています…（少ないイオン数で短く走らせます）")
            sec = runner.estimate(jobs)
            _report_no_draw(runner)
            speeds = runner.speeds
            for j in jobs:
                if j.id in sec:
                    conc, _ = resolve_conc(j, speeds.get(speed_key(j.inp)), workers)   # 実行と同じ本数（バッチに並列数が無ければおまかせ）
                    t = job_seconds(j, speeds, workers)
                    print(f"{j.name}: {sec[j.id]:.4f} 秒/イオン（1 本）、{j.inp.n_ions} イオンを {conc} 本同時で"
                          f"約 {_fmt_sec(t)}")
                else:
                    print(f"{j.name}: 見積もれませんでした")
            total = batch_eta(jobs, speeds, workers, datetime.now())["total_sec"]
            if total is not None:
                print(f"合計 約 {_fmt_sec(total)}（上限 {workers} 本）")
            return 0
        runner.start(jobs)
        _report_no_draw(runner)
        last = None
        while runner.status()["state"] == "running":
            st = runner.status()
            line = "  ".join(f"{j['name']}:{j['state']} {j['done_ions']}/{j['total_ions']}" for j in st["jobs"])
            if st["eta_sec"] is not None:
                line += f"  残り約 {_fmt_sec(st['eta_sec'])}"
            if line != last:
                print(line, flush=True)
                last = line
            time.sleep(1.0)
        runner.wait()
    except KeyboardInterrupt:
        runner.cancel()
        runner.wait(30)
        print("中止しました。")
        return 130
    except SchedulerError as e:
        print(f"実行できませんでした: {e}")
        return 1
    st = runner.status()
    ok = True
    for j in st["jobs"]:
        if j["state"] == "done":
            print(f"完了: {j['name']} -> {j['out_dir']}")
        else:
            ok = False
            print(f"失敗: {j['name']} ({j['state']}): {render(j['error'])}")
    if st["error"]:
        print(f"エラー: {render(st['error'])}")
        ok = False
    if runner.summary_path:
        print(f"要約: {runner.summary_path}")
    return 0 if ok and st["state"] == "done" else 1


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="srim-studio", description="SRIM-2013 を並列・バッチで回す")
    sub = ap.add_subparsers(dest="cmd")
    r = sub.add_parser("run", help="バッチ JSON を実行する")
    r.add_argument("batch")
    r.add_argument("--workers", type=int)
    r.add_argument("--estimate-only", action="store_true", help="見積もって所要時間だけ表示する（少ないイオン数で短く走らせる）")
    r.add_argument("--draw", action="store_true", help="描画を止めない（設定の「描画を止めて高速化」をこの実行だけ切る）")
    r.add_argument("--srim-dir")
    r.add_argument("--work-dir")
    r.add_argument("--out-dir")
    c = sub.add_parser("check", help="SRIM の場所と作業フォルダを検査する")
    c.add_argument("--srim-dir")
    c.add_argument("--work-dir")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    if args.cmd == "run":
        return cmd_run(args)
    if args.cmd == "check":
        return cmd_check(args)
    try:
        from srim_studio.app import main as app_main
    except ImportError as e:
        print(f"画面を開けません（PySide6 を読み込めません）: {e}")
        return 1
    return app_main.run()


if __name__ == "__main__":
    sys.exit(main())
