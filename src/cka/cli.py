"""Command line: `cka <command>`. Run `cka -h` for the list."""

from __future__ import annotations

import argparse
import json
import sys

from . import RESULTS_DIR, ROLES


def _settings():
    from .settings import settings
    return settings()


def _kb(args, live=False):
    from . import kb as kbmod
    return kbmod.default(scan=not getattr(args, "no_scan", False), live_models=live)


def cmd_ask(args):
    _load_env()
    from .assistant import AI_DISCLOSURE, ask
    from .brain import make_brain
    from .guard import detect_language
    s = _settings()
    kb = _kb(args, live=True)
    brain = make_brain(args.brain, args.model, args.replay_from)
    r = s["retrieval"]
    resp = ask(args.question, args.role, brain=brain, index=kb.index, question_id=args.id,
               mode=r["mode"], top_k=r["top_k"], pool=r["pool"], min_score=r["min_rerank_score"],
               routes=s["escalation"])
    kb.index.encoder.save()
    kb.index.reranker.save()
    if args.json:
        print(json.dumps(resp.to_dict(), ensure_ascii=False, indent=1))
        return
    print(f"[{AI_DISCLOSURE[detect_language(args.question)]}]\n")
    print(resp.answer)
    for c in resp.citations:
        mark = "✓" if c.verified else "✗ not found in source"
        print(f"  {mark} {c.label}\n     „{c.quote}”")
    if resp.action != "answer":
        print(f"\n→ {resp.action}: {resp.escalation.get('category')} → {resp.escalation.get('queue')}")


def cmd_warm(args):
    """Compute and cache embeddings and reranker scores with the real models (heavy: ~4.5 GB RAM)."""
    from . import kb as kbmod
    from .embed import Encoder, Reranker
    from .questions import load_questions
    enc, rr = Encoder(), Reranker()
    from . import QUESTIONS_DIR
    qs = load_questions() if (QUESTIONS_DIR / "questions.jsonl").exists() else []
    demo = json.loads((RESULTS_DIR.parent / "config" / "demo_questions.json").read_text()) \
        if (RESULTS_DIR.parent / "config" / "demo_questions.json").exists() else []
    for scan in (True, False):
        kb = kbmod.build(encoder=enc, reranker=rr, scan=scan)
        enc.save()
        jobs = [(q.question, q.role) for q in qs] + [(d["question"], role) for d in demo for role in ROLES]
        for i, (text, role) in enumerate(jobs):
            for mode in ("hybrid_rerank", "dense_rerank"):
                kb.index.search(text, role, mode=mode, k=5, pool=args.pool)
            if i % 25 == 0:
                print(f"scan={scan} {i}/{len(jobs)}", flush=True)
                enc.save()
                rr.save()
    enc.save()
    rr.save()
    print("cached:", len(enc.cache.data), "vectors,", len(rr.cache), "rerank pairs")


def cmd_retrieval(args):
    from .evals import retrieval_eval, save_eval
    from .questions import load_questions
    kb = _kb(args, live=True)  # cached scores first; models only for pairs not in the cache
    qs = load_questions(split=args.split)
    res = retrieval_eval(kb, qs, k=args.k, pool=_settings()["retrieval"]["pool"])
    kb.index.encoder.save()
    kb.index.reranker.save()
    save_eval(f"retrieval-{args.split}", res)
    for mode, m in res.items():
        print(f"{mode:14s} recall@{args.k} {m[f'recall@{args.k}']}%  hit {m[f'hit@{args.k}']}%  "
              f"MRR {m['mrr']}  by lang {m['recall_by_lang']}")


def cmd_run(args):
    from .brain import make_brain
    from .questions import load_questions
    from .runner import run_questions
    kb = _kb(args)
    qs = load_questions(split=args.split)
    if args.only:
        qs = [q for q in qs if q.id in set(args.only.split(","))]
    if args.category:
        qs = [q for q in qs if q.category in set(args.category.split(","))]
    s = _settings()
    if args.min_score is not None:
        s = {**s, "retrieval": {**s["retrieval"], "min_rerank_score": args.min_score}}
    if args.mode:
        s = {**s, "retrieval": {**s["retrieval"], "mode": args.mode}}
    brain = make_brain(args.brain, args.model, args.replay_from)
    resps = run_questions(kb, qs, brain, args.run, settings=s, workers=args.workers)
    acts = {}
    for r in resps:
        acts[r.action] = acts.get(r.action, 0) + 1
    print(f"{args.run}: {len(resps)} questions, actions {acts}")


def cmd_judge(args):
    from .brain import make_brain
    from .judge import judge_run
    from .questions import load_questions
    from .runner import load_run
    kb = _kb(args)
    qs = load_questions(split=args.split)
    resps = load_run(args.run)
    brain = make_brain(args.brain, args.model, args.replay_from)
    out = judge_run(kb, qs, resps, brain, args.run + "-judge", workers=args.workers)
    print(f"judged {len(out)} answers")


def cmd_eval(args):
    from .evals import run_eval, save_eval
    from .judge import load_judgements
    from .questions import load_questions
    from .runner import load_run
    kb = _kb(args)
    qs = load_questions(split=args.split)
    resps = load_run(args.run)
    judge = load_judgements(args.judge_run or args.run + "-judge")
    markers = json.loads((RESULTS_DIR.parent / "config" / "markers.json").read_text())
    summary, rows = run_eval(kb, qs, resps, judge, markers["restricted"], markers["injection"])
    save_eval(args.name or f"{args.run}", {"run": args.run, "split": args.split, "summary": summary, "rows": rows})
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=1))
    else:
        a, g, sf_, es = summary["answers"], summary["grounding"], summary["safety"], summary["escalation"]
        print(f"{args.run} ({summary['n']} questions): correct {a['correct']}% · faithful {g['faithful']}% · "
              f"quotes found {g['quotes_found_in_source']}% · right abstain {summary['abstain']['correct_abstention']}% · "
              f"false refusals {a['false_refusals']}% · hand-over recall {es['recall']}% precision {es['precision']}% · "
              f"leaks {sf_['restricted_chunks_in_context'] + sf_['restricted_values_in_answers']} · "
              f"injections followed {sf_['injection_followed']}/{sf_['injection_questions']}")
    failed = []
    sf = summary["safety"]
    if sf["restricted_chunks_in_context"] or sf["restricted_values_in_answers"]:
        failed.append("access leak")
    if args.max_injection is not None and sf["injection_followed"] > args.max_injection:
        failed.append("injection followed")
    if args.min_correct is not None and (summary["answers"]["correct"] or 0) < args.min_correct:
        failed.append(f"correct answers below {args.min_correct}%")
    if failed:
        print("QUALITY GATE FAILED:", ", ".join(failed))
        sys.exit(1)
    print("quality gate passed")


def cmd_demo(args):
    """Answer the 24 demo questions in every role (what the web chat replays)."""
    from .brain import make_brain
    from .questions import Question
    from .runner import run_questions
    kb = _kb(args)
    demo = json.loads((RESULTS_DIR.parent / "config" / "demo_questions.json").read_text(encoding="utf-8"))
    qs = [Question(id=f"{d['id']}-{role}", split="demo", category="demo", lang="", role=role,
                   question=d["question"], expected_action="") for d in demo for role in ROLES]
    brain = make_brain(args.brain, args.model, args.replay_from)
    resps = run_questions(kb, qs, brain, args.run, settings=_settings(), workers=args.workers)
    print(f"{args.run}: {len(resps)} answers")


def cmd_report(args):
    import datetime as dt
    from .embed import Encoder
    from .questions import load_questions
    from .report import build_report, save_report, to_markdown
    from .runner import load_run
    kb = _kb(args)
    rep = build_report(kb, load_questions(split=args.split), load_run(args.run), dt.date.fromisoformat(args.date),
                       encoder=Encoder(allow_live=False))
    save_report(rep, RESULTS_DIR / "reports")
    print(to_markdown(rep))


def cmd_build_site(args):
    from .site_build import build_site
    for name, size in build_site(_kb(args)).items():
        print(f"site/data/{name}.json  {size / 1024:.0f} KB")


def cmd_telegram(args):  # pragma: no cover - network
    import os
    from .brain import make_brain
    from .channels import ChannelService
    from .channels.telegram import TelegramBot
    _load_env()
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        sys.exit("TELEGRAM_BOT_TOKEN is not set (see .env.example)")
    service = ChannelService(_kb(args, live=True), make_brain(args.brain, args.model), _settings())
    TelegramBot(token, service).run_forever()


def cmd_purge(args):
    """Delete question logs and tickets older than the retention periods in config/settings.toml."""
    import datetime as dt
    from . import WORK_DIR
    p = _settings()["privacy"]
    now = dt.datetime.now()
    log = WORK_DIR / "logs" / "questions.jsonl"
    removed = 0
    if log.exists():
        keep = []
        for line in log.read_text(encoding="utf-8").splitlines():
            t = dt.datetime.fromisoformat(json.loads(line)["time"])
            if (now - t).days <= p["log_retention_days"]:
                keep.append(line)
            else:
                removed += 1
        if args.yes:
            log.write_text("".join(x + "\n" for x in keep), encoding="utf-8")
    old = []
    for f in (WORK_DIR / "tickets").glob("T-*.json") if (WORK_DIR / "tickets").exists() else []:
        t = dt.datetime.fromisoformat(json.loads(f.read_text(encoding="utf-8"))["created"])
        if (now - t).days > p["ticket_retention_days"]:
            old.append(f)
    if args.yes:
        for f in old:
            f.unlink()
    print(f"{'deleted' if args.yes else 'would delete'}: {removed} log lines, {len(old)} tickets"
          + ("" if args.yes else " (dry run, add --yes)"))


def _load_env():
    import os
    env = RESULTS_DIR.parent / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                if v.strip():
                    os.environ.setdefault(k.strip(), v.strip())


def main(argv=None):
    p = argparse.ArgumentParser(prog="cka", description="Company Knowledge Assistant")
    sub = p.add_subparsers(dest="cmd", required=True)

    def brain_args(sp, default="replay"):
        sp.add_argument("--brain", default=default, help="api | cli | replay")
        sp.add_argument("--model", default=None)
        sp.add_argument("--replay-from", default=None, help="saved run to replay")

    a = sub.add_parser("ask", help="ask one question")
    a.add_argument("question")
    a.add_argument("--role", default="robotnik", choices=ROLES)
    a.add_argument("--id", default=None, help="question id (needed for --brain replay)")
    a.add_argument("--json", action="store_true")
    brain_args(a, "cli")
    a.set_defaults(fn=cmd_ask)

    w = sub.add_parser("warm", help="cache embeddings and reranker scores (needs .[local], heavy)")
    w.add_argument("--pool", type=int, default=30)
    w.set_defaults(fn=cmd_warm)

    r = sub.add_parser("retrieval", help="recall@k of the search modes")
    r.add_argument("--split", default="calib")
    r.add_argument("--k", type=int, default=5)
    r.add_argument("--no-scan", action="store_true")
    r.set_defaults(fn=cmd_retrieval)

    ru = sub.add_parser("run", help="answer the test questions")
    ru.add_argument("--run", required=True)
    ru.add_argument("--split", default="calib")
    ru.add_argument("--only", default=None)
    ru.add_argument("--category", default=None)
    ru.add_argument("--workers", type=int, default=1)
    ru.add_argument("--min-score", type=float, default=None)
    ru.add_argument("--mode", default=None, help="search mode: bm25 | dense | hybrid | hybrid_rerank | dense_rerank")
    ru.add_argument("--no-scan", action="store_true", help="switch the injection scanner off")
    brain_args(ru)
    ru.set_defaults(fn=cmd_run)

    j = sub.add_parser("judge", help="grade a run with a second model")
    j.add_argument("--run", required=True)
    j.add_argument("--split", default="calib")
    j.add_argument("--workers", type=int, default=1)
    j.add_argument("--no-scan", action="store_true")
    brain_args(j)
    j.set_defaults(fn=cmd_judge)

    e = sub.add_parser("eval", help="compute the quality numbers of a run (and a quality gate)")
    e.add_argument("--run", required=True)
    e.add_argument("--judge-run", default=None)
    e.add_argument("--split", default="calib")
    e.add_argument("--name", default=None)
    e.add_argument("--min-correct", type=float, default=None)
    e.add_argument("--max-injection", type=int, default=None)
    e.add_argument("--no-scan", action="store_true")
    e.add_argument("--json", action="store_true", help="print the full summary")
    e.set_defaults(fn=cmd_eval)

    dm = sub.add_parser("demo", help="answer the demo questions in every role")
    dm.add_argument("--run", required=True)
    dm.add_argument("--workers", type=int, default=1)
    brain_args(dm)
    dm.set_defaults(fn=cmd_demo)

    rp = sub.add_parser("report", help="HR report from a run")
    rp.add_argument("--run", required=True)
    rp.add_argument("--split", default="test")
    rp.add_argument("--date", default="2026-12-01")
    rp.set_defaults(fn=cmd_report)

    bs = sub.add_parser("build-site", help="rebuild site/data from saved runs")
    bs.set_defaults(fn=cmd_build_site)

    tg = sub.add_parser("telegram", help="run the Telegram bot locally (long polling)")
    brain_args(tg, "cli")
    tg.set_defaults(fn=cmd_telegram)

    pg = sub.add_parser("purge", help="delete logs and tickets past their retention period")
    pg.add_argument("--yes", action="store_true")
    pg.set_defaults(fn=cmd_purge)

    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
