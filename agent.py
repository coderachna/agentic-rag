"""The agent: plan -> search each sub-question -> reflect -> answer -> verify.

Usage:
    python agent.py "Summarize Project X"
    python agent.py --draft "Summarize Project X"     # also show the unchecked draft
    python agent.py                                   # interactive mode

The steps:
  1. PLAN      Gemini splits the question into small sub-questions, rewrites each into
               good search words, and picks which sources to search (gmail/notion/jira).
  2. SEARCH    Hybrid search (meaning + keywords) for each sub-question, only in its sources.
  3. REFLECT   Gemini looks at the evidence: is anything missing? If so, it asks for more
               searches (at most MAX_ROUNDS extra rounds, so it can never loop forever).
  4. ANSWER    All evidence is numbered [1], [2], ... and Gemini writes a cited answer,
               organised by sub-question.
  5. VERIFY    A second call checks every sentence against its citations (from ask.py).
"""
import sys

from ask import all_chunks, answer_and_verify, chunk_id, client, print_sources, retrieve
from llm import chat_json

SOURCES = {
    "gmail": "emails: discussions, decisions, kickoff goals, vendor updates",
    "notion": "project plan page (goals, scope, team) and the task list "
              "(every task with status, due date, owner)",
    "jira": "engineering issues: status, blockers, comments, and a change history "
            "(due date and status changes, with dates)",
}
MAX_SUBQUESTIONS = 5
HITS_PER_SEARCH = 3
MAX_ROUNDS = 2          # extra search rounds the reflection step may ask for
MAX_EVIDENCE = 12       # most chunks chosen by search score
MAX_SIBLINGS = 4        # files with this many chunks or fewer are always sent whole

source_list = "\n".join(f"- {name}: {desc}" for name, desc in SOURCES.items())

PLAN_PROMPT = f"""You plan searches for a question about a software project.
The available sources are:
{source_list}

Split the user's question into 1 to {MAX_SUBQUESTIONS} small sub-questions that together answer it.
A simple, specific question needs only 1 sub-question. A broad request like a summary or
status report needs several (for example goals, task progress, deadline changes, blockers).
For each sub-question give:
- "question": the sub-question in plain words
- "search": search words for it, including synonyms and different word forms
  (for example "blocked blocker blockers stuck waiting")
- "sources": the 1 to 3 source names most likely to contain the answer

Reply with JSON only, in this shape:
{{"subquestions": [{{"question": "...", "search": "...", "sources": ["jira"]}}]}}"""

REFLECT_PROMPT = f"""You check whether collected evidence is enough to answer a question.
The available sources are:
{source_list}

You get the question, the sub-questions, and the evidence found so far.
If every sub-question is answered by the evidence, reply {{"enough": true, "missing": []}}.
If something important is missing, reply {{"enough": false, "missing": [...]}} with at most 2
new searches, each as {{"question": "...", "search": "...", "sources": ["..."]}}.
Do not ask again for something the evidence already covers.
Reply with JSON only."""


def clean_steps(raw, limit):
    """Keep only well-formed steps with known source names (the LLM's JSON is not trusted)."""
    steps = []
    for item in (raw or [])[:limit]:
        if not isinstance(item, dict) or not item.get("question"):
            continue
        sources = [s for s in item.get("sources", []) if s in SOURCES] or list(SOURCES)
        steps.append({"question": str(item["question"]),
                      "search": str(item.get("search") or item["question"]),
                      "sources": sources})
    return steps


def plan(question):
    try:
        steps = clean_steps(chat_json(PLAN_PROMPT, f"Question: {question}").get("subquestions"),
                            MAX_SUBQUESTIONS)
    except Exception as e:  # bad JSON or API trouble: fall back to plain RAG
        print(f"  (planner failed: {e}; searching everything instead)")
        steps = []
    return steps or [{"question": question, "search": question, "sources": list(SOURCES)}]


def search(step, pool):
    """Run one sub-question's search and add new chunks to the evidence pool."""
    hits = retrieve(step["search"], top_n=HITS_PER_SEARCH, sources=step["sources"], verbose=False)
    for score, c in hits:
        cid = chunk_id(c)
        if cid in pool:
            pool[cid]["score"] = max(pool[cid]["score"], score)
        else:
            pool[cid] = {"chunk": c, "score": score, "step": step["question"]}
    found = ", ".join(chunk_id(c) for _, c in hits) or "nothing"
    print(f"  search  [{'/'.join(step['sources'])}] \"{step['search']}\" -> {found}")


def add_neighbors(best):
    """When a chunk comes from a small file, also add that file's other chunks.

    Chunking can split one table (like the Notion task list) into two chunks. If search
    finds only one half, the answer would miss rows. Small files are sent whole instead.
    """
    by_file = {}
    for c in all_chunks:
        by_file.setdefault((c["source"], c["file"]), []).append(c)
    chosen = {chunk_id(e["chunk"]) for e in best}
    out = []
    for e in best:
        out.append(e)
        siblings = by_file.get((e["chunk"]["source"], e["chunk"]["file"]), [])
        if len(siblings) <= MAX_SIBLINGS:
            for c in sorted(siblings, key=lambda c: c["chunk"]):
                if chunk_id(c) not in chosen:
                    chosen.add(chunk_id(c))
                    out.append({"chunk": c, "score": e["score"], "step": e["step"], "added": True})
    return out


def reflect(question, steps, pool):
    summary = "\n".join(f"- ({e['chunk']['source']} | {e['chunk']['title']}) {e['chunk']['text'][:400]}"
                        for e in pool.values())
    asked = "\n".join(f"- {s['question']}" for s in steps)
    try:
        verdict = chat_json(REFLECT_PROMPT, f"Question: {question}\n\nSub-questions:\n{asked}"
                                            f"\n\nEvidence so far:\n{summary}")
    except Exception as e:
        print(f"  (reflection failed: {e}; continuing with what we have)")
        return []
    if verdict.get("enough", True):
        return []
    return clean_steps(verdict.get("missing"), 2)


def run(question, show_draft=False):
    print(f"\nQ: {question}")
    steps = plan(question)
    print("PLAN")
    for i, s in enumerate(steps, 1):
        print(f"  {i}. {s['question']}  -> {', '.join(s['sources'])}")

    print("SEARCH")
    pool = {}
    for step in steps:
        search(step, pool)

    done = {(s["search"].lower(), tuple(s["sources"])) for s in steps}
    for round_no in range(1, MAX_ROUNDS + 1):
        extra = reflect(question, steps, pool)
        if not extra:
            print(f"REFLECT (round {round_no}): evidence is enough")
            break
        # Never repeat a search that already ran: it would find the same chunks again.
        extra = [s for s in extra if (s["search"].lower(), tuple(s["sources"])) not in done]
        done |= {(s["search"].lower(), tuple(s["sources"])) for s in extra}
        if not extra:
            print(f"REFLECT (round {round_no}): wants more, but only searches already done")
            break
        print(f"REFLECT (round {round_no}): missing -> {', '.join(s['question'] for s in extra)}")
        for step in extra:
            search(step, pool)
        steps += extra
    else:
        print("REFLECT: stopped after the maximum number of rounds")

    # Keep the strongest chunks, grouped by the sub-question that found them, THEN number them.
    order = {s["question"]: i for i, s in enumerate(steps)}
    best = sorted(pool.values(), key=lambda e: -e["score"])[:MAX_EVIDENCE]
    best.sort(key=lambda e: (order.get(e["step"], 99), -e["score"]))
    best = add_neighbors(best)
    hits = [(e["score"], e["chunk"]) for e in best]
    added = [chunk_id(e["chunk"]) for e in best if e.get("added")]
    print(f"EVIDENCE  {len(pool)} chunks found, {len(hits)} sent to the answer step"
          + (f" (added the rest of their files: {', '.join(added)})" if added else ""))

    layout = "\n".join(f"- {s['question']}" for s in steps)
    extra_rules = (f"\nOrganise the answer as short sections, one per sub-question below, each "
                   f"with a bold heading. Skip a section if the evidence has nothing for it.\n{layout}")
    final = answer_and_verify(question, hits, extra_rules, show_draft)
    print(f"\nANSWER\n{final}\n")
    print_sources(hits)
    return final, hits


if __name__ == "__main__":
    show = "--draft" in sys.argv
    args = [a for a in sys.argv[1:] if a != "--draft"]
    try:
        if args:
            run(" ".join(args), show)
        else:
            while question := input("\nAsk the agent (press Enter to quit): ").strip():
                run(question, show)
    finally:
        client.close()