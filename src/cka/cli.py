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
            for mode in ("hybrid_rerank",):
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
    kb = _kb(args)
    qs = load_questions(split=args.split)
    res = retrieval_eval(kb, qs, k=args.k, pool=_settings()["retrieval"]["pool"])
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
    print(json.dumps(summary, ensure_ascii=False, indent=1))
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
    e.set_defaults(fn=cmd_eval)

    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
