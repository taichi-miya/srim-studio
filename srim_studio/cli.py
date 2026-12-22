"""コマンドライン: srim-studio [run <batch.json> | check]。引数なしは画面を開く。"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

from . import i18n
from .core.batch import load_batch, to_job, validate_batch
from .core.config import config_dir, load_config, resolve_srim_dir, unchosen_language, validate_work_dir
from .core.elements import load_atomdata
from .core.platform import check_srim_dir
from .core.messages import render
from .core.eta import batch_eta, job_seconds
from .core.scheduler import Runner, SchedulerError, resolve_conc, speed_key


def _srim_dir_or_report(args, cfg) -> Path | None:
    p = resolve_srim_dir(cfg, getattr(args, "srim_dir", None))
    if p is None:
        print(i18n.t("cli.srim_not_set"))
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
    print(i18n.t("cli.srim_ok", path=p))
    work = Path(args.work_dir or cfg.work_dir) if (args.work_dir or cfg.work_dir) else None
    if work is None:
        print(i18n.t("cli.no_work_dir"))
        return 1
    problems = validate_work_dir(work)
    for m in problems:
        print(m)
    if not problems:
        print(i18n.t("cli.work_dir_ok", path=work))
    return 1 if problems else 0


def _fmt_sec(s: float) -> str:
    s = int(round(s))
    if s >= 3600:
        return i18n.t("cli.time.h_m", h=s // 3600, m=s % 3600 // 60)
    return i18n.t("cli.time.m_s", m=s // 60, s=s % 60)


def _report_no_draw(runner) -> None:
    if runner.no_draw_notice:
        print(runner.no_draw_notice)
    elif runner.no_draw_active:
        print(i18n.t("cli.no_draw_active"))


def cmd_run(args) -> int:
    cfg = load_config()
    srim = _srim_dir_or_report(args, cfg)
    if srim is None:
        return 1
    try:
        specs = load_batch(args.batch)
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(i18n.t("cli.batch_unreadable", error=e))
        return 2
    if not specs:
        print(i18n.t("cli.batch_empty"))
        return 2
    atomdata = load_atomdata(srim / "Data" / "ATOMDATA")
    errs = validate_batch(specs, atomdata)
    if errs:
        print("\n".join(errs))
        return 2
    work = args.work_dir or cfg.work_dir
    problems = validate_work_dir(work) if work else [i18n.t("cli.no_work_dir")]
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
            print(i18n.t("cli.estimating"))
            sec = runner.estimate(jobs)
            _report_no_draw(runner)
            speeds = runner.speeds
            for j in jobs:
                if j.id in sec:
                    conc, _ = resolve_conc(j, speeds.get(speed_key(j.inp)), workers)   # 実行と同じ本数（バッチに並列数が無ければおまかせ）
                    t = job_seconds(j, speeds, workers)
                    print(i18n.tn("cli.estimate_line", j.inp.n_ions, name=j.name, sec=f"{sec[j.id]:.4f}", conc=conc,
                                  time=_fmt_sec(t)))
                else:
                    print(i18n.t("cli.estimate_failed", name=j.name))
            total = batch_eta(jobs, speeds, workers, datetime.now())["total_sec"]
            if total is not None:
                print(i18n.t("cli.estimate_total", time=_fmt_sec(total), workers=workers))
            return 0
        runner.start(jobs)
        _report_no_draw(runner)
        last = None
        while runner.status()["state"] == "running":
            st = runner.status()
            line = "  ".join(f"{j['name']}:{j['state']} {j['done_ions']}/{j['total_ions']}" for j in st["jobs"])
            if st["eta_sec"] is not None:
                line += i18n.t("cli.remaining", time=_fmt_sec(st["eta_sec"]))
            if line != last:
                print(line, flush=True)
                last = line
            time.sleep(1.0)
        runner.wait()
    except KeyboardInterrupt:
        runner.cancel()
        runner.wait(30)
        print(i18n.t("cli.cancelled"))
        return 130
    except SchedulerError as e:
        print(i18n.t("cli.run_failed", error=e))
        return 1
    st = runner.status()
    ok = True
    for j in st["jobs"]:
        if j["state"] == "done":
            print(i18n.t("cli.job_done", name=j["name"], out=j["out_dir"]))
        else:
            ok = False
            print(i18n.t("cli.job_failed", name=j["name"], state=j["state"], error=render(j["error"])))
    if st["error"]:
        print(i18n.t("cli.error", error=render(st["error"])))
        ok = False
    if runner.summary_path:
        print(i18n.t("cli.summary", path=runner.summary_path))
    return 0 if ok and st["state"] == "done" else 1


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="srim-studio", description=i18n.t("cli.help.description"))
    sub = ap.add_subparsers(dest="cmd")
    r = sub.add_parser("run", help=i18n.t("cli.help.run"))
    r.add_argument("batch")
    r.add_argument("--workers", type=int)
    r.add_argument("--estimate-only", action="store_true", help=i18n.t("cli.help.estimate_only"))
    r.add_argument("--draw", action="store_true", help=i18n.t("cli.help.draw"))
    r.add_argument("--srim-dir")
    r.add_argument("--work-dir")
    r.add_argument("--out-dir")
    c = sub.add_parser("check", help=i18n.t("cli.help.check"))
    c.add_argument("--srim-dir")
    c.add_argument("--work-dir")
    return ap


def set_cli_language() -> None:
    """CLI の言語：設定の language、未選択ならアプリの初回の窓の初期選択と同じ（unchosen_language）。設定は書き換えない。
    隠した言語は出さない。言語の選択を開くまでは日本語。"""
    if not i18n.choice_open():
        i18n.set_language("ja")
        return
    try:
        lang = load_config().language
    except Exception:  # noqa: BLE001  設定が読めなくても CLI は動かす
        lang = ""
    i18n.set_language(i18n.usable(lang) or unchosen_language())


def _tolerate_unencodable() -> None:
    """出力先の文字コードに無い字で落ちないようにする（日本語の Windows で韓国語・中国語をファイルに向けたときなど）。
    文字コードは変えず、書けない字だけ \\uXXXX にする（書ける字のバイトはそのまま。計算の途中で止めない）。"""
    for s in (sys.stdout, sys.stderr):
        if getattr(s, "errors", None) in ("strict", "surrogateescape") and hasattr(s, "reconfigure"):
            s.reconfigure(errors="backslashreplace")


def main(argv: list[str] | None = None) -> int:
    _tolerate_unencodable()
    set_cli_language()
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    if args.cmd == "run":
        return cmd_run(args)
    if args.cmd == "check":
        return cmd_check(args)
    try:
        from srim_studio.app import main as app_main
    except ImportError as e:
        print(i18n.t("cli.no_gui", error=e))
        return 1
    return app_main.run()


if __name__ == "__main__":
    sys.exit(main())
