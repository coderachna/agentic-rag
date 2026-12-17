"""Score plain RAG (ask.py) and the agent (agent.py) on a fixed set of test questions.

Usage:
    python evaluate.py                       # both systems, all questions
    python evaluate.py --systems agent       # only the agent
    python evaluate.py --only goal,summary   # only some questions (by id)
    python evaluate.py --pause 5             # wait 5 s between questions (rate limits)

What it measures for every answer:
  fact recall     share of the expected facts that appear in the answer
  pass            all facts found (or, for unanswerable questions, "Not found" said)
  citations       share of sentences that carry a citation like [1]
  seconds, calls  time taken and number of Gemini requests
Results go to eval_results.json (with full answers) and eval_report.md (tables).
"""
import argparse
import contextlib
import io
import json
import re
import time
from datetime import datetime

import agent
import ask
import llm

SYSTEMS = {"rag": ask.ask, "agent": agent.run}


def norm(text):
    return text.lower().replace("\u2019", "'").replace("\u2011", "-")


def has(answer, alternative):
    """True if the answer contains this spelling as whole words (a plural 's' is allowed).

    Whole words matter: "dec 1" must not match inside "dec 17", and "8" not inside "2026-12-08".
    """
    alt = norm(alternative)
    return re.search(rf"(?<![a-z0-9]){re.escape(alt)}s?(?![a-z0-9])", answer) is not None


def says_not_found(answer):
    return "not found in the sources" in answer


def citation_coverage(answer):
    """Share of real sentences (headings and fragments skipped) that end with a citation."""
    lines = [l for l in answer.splitlines() if l.strip() and not re.fullmatch(r"\s*\*\*.*\*\*\s*", l)]
    sentences = [s for s in re.split(r"(?<=[.!?])\s+|\n", " \n".join(lines)) if len(s.split()) >= 4]
    if not sentences:
        return None
    return sum(bool(re.search(r"\[\d+", s)) for s in sentences) / len(sentences)


def score(item, answer):
    a = norm(answer)
    if item.get("answerable", True) is False:
        ok = says_not_found(a)
        return {"pass": ok, "fact_recall": 1.0 if ok else 0.0, "missing": [] if ok else ["should say not found"],
                "citations": None}
    found = [any(has(a, alt) for alt in fact) for fact in item["facts"]]
    # A "Not found" for one minor part is fine (the agent writes one section per
    # sub-question); what counts is whether every expected fact is in the answer.
    return {"pass": all(found),
            "fact_recall": sum(found) / len(found),
            "missing": [fact[0] for fact, ok in zip(item["facts"], found) if not ok],
            "citations": citation_coverage(answer)}


def run_one(system, question):
    before, start = llm.CALLS, time.time()
    log = io.StringIO()
    try:
        with contextlib.redirect_stdout(log):          # hide the step-by-step printing
            answer, hits = SYSTEMS[system](question)
        error = None
    except Exception as e:                               # one failure must not stop the whole run
        answer, hits, error = "", [], f"{type(e).__name__}: {e}"
    trace = log.getvalue()
    plan_part = trace.split("PLAN", 1)[1].split("SEARCH", 1)[0] if "PLAN" in trace else None
    return {"answer": answer, "error": error, "seconds": round(time.time() - start, 1),
            "calls": llm.CALLS - before, "sources": sorted({c["source"] for _, c in hits}),
            # agent only: how many sub-questions the planner made (lines like "  1. ...")
            "subquestions": (len(re.findall(r"^\s+\d+\. ", plan_part, flags=re.M))
                             if plan_part is not None else None),
            "warnings": [l.strip() for l in trace.splitlines() if "WARNING" in l],
            "trace": trace}                     # full step-by-step log, kept for debugging


def pct(x):
    return "-" if x is None else f"{x * 100:.0f}%"


def mean(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def summary_rows(results, systems):
    rows = [["System", "Pass", "Fact recall", "Citations", "Avg seconds", "Avg calls"]]
    for s in systems:
        r = [x for x in results if x["system"] == s]
        rows.append([s, f"{sum(x['pass'] for x in r)}/{len(r)}", pct(mean(x["fact_recall"] for x in r)),
                     pct(mean(x["citations"] for x in r)), f"{mean(x['seconds'] for x in r):.1f}",
                     f"{mean(x['calls'] for x in r):.1f}"])
    return rows


def by_type_rows(results, systems):
    types = list(dict.fromkeys(x["type"] for x in results))
    rows = [["Question type"] + [f"{s} recall" for s in systems]]
    for t in types:
        rows.append([t] + [pct(mean(x["fact_recall"] for x in results if x["type"] == t and x["system"] == s))
                           for s in systems])
    return rows


def table(rows):
    widths = [max(len(str(r[i])) for r in rows) for i in range(len(rows[0]))]
    line = lambda r: "  ".join(str(c).ljust(w) for c, w in zip(r, widths))
    return "\n".join([line(rows[0]), line(["-" * w for w in widths])] + [line(r) for r in rows[1:]])


def markdown(rows):
    out = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * len(rows[0])]
    return "\n".join(out + ["| " + " | ".join(str(c) for c in r) + " |" for r in rows[1:]])


def main():
    p = argparse.ArgumentParser(description="Evaluate plain RAG and the agent.")
    p.add_argument("--systems", default="rag,agent")
    p.add_argument("--only", default="", help="comma-separated question ids")
    p.add_argument("--pause", type=float, default=0, help="seconds to wait between questions")
    p.add_argument("--repeat", type=int, default=1,
                   help="ask every question this many times; answers vary, so averages are fairer")
    args = p.parse_args()

    systems = [s for s in args.systems.split(",") if s in SYSTEMS]
    items = json.load(open("eval_questions.json", encoding="utf-8"))["questions"]
    if args.only:
        wanted = set(args.only.split(","))
        items = [q for q in items if q["id"] in wanted]

    results = []
    runs = [(q, s, rep) for rep in range(1, args.repeat + 1) for q in items for s in systems]
    total = len(runs)
    for n, (item, system, rep) in enumerate(runs, 1):
        out = run_one(system, item["question"])
        res = {"id": item["id"], "type": item["type"], "system": system, "run": rep,
               "question": item["question"], **out, **score(item, out["answer"])}
        if out["error"]:
            res.update({"pass": False, "fact_recall": 0.0, "missing": [out["error"]]})
        results.append(res)
        mark = "PASS" if res["pass"] else "FAIL"
        miss = f"  missing: {', '.join(res['missing'])}" if res["missing"] else ""
        plan = f"  {res['subquestions']} sub-q" if res["subquestions"] is not None else ""
        print(f"[{n}/{total}] {mark}  {system:5s}  {item['id']:15s} recall {pct(res['fact_recall']):>4s}  "
              f"{res['seconds']:>5.1f}s  {res['calls']} calls{plan}{miss}")
        for w in res["warnings"]:
            print(f"        {w}")
        if args.pause:
            time.sleep(args.pause)

    summary, types = summary_rows(results, systems), by_type_rows(results, systems)
    print("\nSUMMARY\n" + table(summary) + "\n\nBY QUESTION TYPE\n" + table(types))

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    json.dump({"run_at": stamp, "results": results},
              open("eval_results.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    detail = [["Question", "System", "Pass", "Recall", "Missing"]] + [
        [r["id"], r["system"], "yes" if r["pass"] else "no", pct(r["fact_recall"]), ", ".join(r["missing"])]
        for r in results]
    with open("eval_report.md", "w", encoding="utf-8") as f:
        f.write(f"# Evaluation report ({stamp})\n\n## Summary\n\n{markdown(summary)}\n\n"
                f"## By question type\n\n{markdown(types)}\n\n## Every question\n\n{markdown(detail)}\n")
    print("\nSaved eval_results.json (full answers) and eval_report.md")


if __name__ == "__main__":
    try:
        main()
    finally:
        ask.client.close()