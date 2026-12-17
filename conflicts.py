"""Find tasks whose status or due date differs between sources (e.g. Notion vs Jira).

The AI is not reliable at noticing that two sources disagree, so code checks first:
  1. Read task facts from the evidence chunks:
       Notion rows:  "Task: Identity verification (Sri Lanka) | Status: In progress | Due: 2026-12-01 | ..."
       Jira issues:  "Issue KAN-5: Identity verification for Sri Lanka. Status: Blocked. ... Due: 2026-12-08."
  2. Match the same task across sources by the words in its name.
  3. Compare status and due date, and describe every difference for the answer prompt.
"""
import re

STOPWORDS = {"a", "an", "and", "for", "in", "of", "the", "to"}
SAME_NAME = 0.6           # share of shared name words needed to call two tasks the same
STATUS_ALIASES = {"to do": "not started", "todo": "not started", "open": "not started",
                  "not started": "not started", "in progress": "in progress",
                  "done": "done", "closed": "done", "blocked": "blocked"}
DATE = r"\d{4}-\d{2}-\d{2}"


def name_words(name):
    return {w for w in re.findall(r"[a-z0-9]+", name.lower()) if w not in STOPWORDS}


def same_task(a, b):
    wa, wb = name_words(a), name_words(b)
    return bool(wa and wb) and len(wa & wb) / len(wa | wb) >= SAME_NAME


def norm_status(status):
    s = status.strip().lower()
    return STATUS_ALIASES.get(s, s)


def task_facts(number, chunk):
    """All task facts in one evidence chunk. number = its citation number [n]."""
    text, facts = chunk["text"], []
    base = {"cite": number, "source": chunk["source"], "updated": chunk.get("date", "")}

    # Notion database rows: each row starts with "Task: " and has "Name: value" parts split by " | "
    for row in re.findall(r"Task: (.*?)(?=\s+Task: |$)", text):
        parts = dict(p.split(": ", 1) for p in ("Task: " + row).split(" | ") if ": " in p)
        if parts.get("Task"):
            facts.append({**base, "task": parts["Task"].strip(),
                          "status": norm_status(parts["Status"]) if parts.get("Status") else None,
                          "due": (re.search(DATE, parts.get("Due", "")) or [None])[0]})

    # Jira issues: "Issue KEY: summary. Status: X. ... Due: YYYY-MM-DD."
    m = re.search(r"Issue ([A-Z]+-\d+): (.+?)\. Status: (.+?)\.", text)
    if m:
        due = re.search(rf"Due: ({DATE})", text)
        facts.append({**base, "task": f"{m.group(2)} ({m.group(1)})",
                      "status": norm_status(m.group(3)), "due": due.group(1) if due else None})
    return facts


def find_conflicts(hits):
    """hits = numbered evidence [(score, chunk), ...]. Returns a list of disagreements."""
    facts = [f for n, (_, c) in enumerate(hits, 1) for f in task_facts(n, c)]
    conflicts, seen = [], set()
    for i, a in enumerate(facts):
        for b in facts[i + 1:]:
            if a["source"] == b["source"] or not same_task(a["task"], b["task"]):
                continue
            for field in ("status", "due"):
                if a[field] and b[field] and a[field] != b[field]:
                    key = (frozenset(name_words(a["task"])), field)
                    if key not in seen:
                        seen.add(key)
                        newer, older = sorted((a, b), key=lambda f: f["updated"], reverse=True)
                        conflicts.append({"task": a["task"], "field": field,
                                          "newer": newer, "older": older})
    return conflicts


def describe(conflicts):
    """Plain-text lines for the prompt, e.g. '- Identity verification ...: status is ...'."""
    lines = []
    for c in conflicts:
        n, o = c["newer"], c["older"]
        word = "status" if c["field"] == "status" else "due date"
        same_day = n["updated"] == o["updated"]
        lines.append(f"- {c['task']}: {word} is \"{n[c['field']]}\" in [{n['cite']}] ({n['source']}, "
                     f"updated {n['updated']}) but \"{o[c['field']]}\" in [{o['cite']}] ({o['source']}, "
                     f"updated {o['updated']})."
                     + ("" if same_day else f" [{n['cite']}] is newer."))
    return "\n".join(lines)
