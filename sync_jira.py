"""Sync live Jira issues (with their change history) into data/jira/ for ingest.py.

Each issue becomes one .md file:
    Issue PX-2: Identity verification for Sri Lanka. Status: Blocked. Priority: High. ...
    Description ...
    2026-12-16: due date changed from 2026-12-01 to 2026-12-08 by Aman Verma.
    Comment by Aman Verma on 2026-12-16: vendor has not sent sandbox credentials.

Usage:
    python sync_jira.py
    python ingest.py
"""
import os
import re
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv()
OUT_DIR = Path("data/jira")
FIELDS = ["summary", "status", "priority", "assignee", "reporter", "duedate",
          "description", "labels", "updated", "comment"]


def make_client(transport=None):
    site = os.getenv("JIRA_URL", "").rstrip("/")
    email, token = os.getenv("JIRA_EMAIL", ""), os.getenv("JIRA_TOKEN", "")
    if not (site and email and token):
        raise SystemExit("Add JIRA_URL, JIRA_EMAIL and JIRA_TOKEN to your .env file.")
    # Same IPv4 fix as llm.py: IPv6 connections hang on this network.
    transport = transport or httpx.HTTPTransport(local_address="0.0.0.0")
    return httpx.Client(base_url=site, auth=(email, token), timeout=30, transport=transport,
                        headers={"Accept": "application/json"})


def check(resp):
    if resp.status_code in (401, 403):
        raise SystemExit(f"Jira rejected the login ({resp.status_code}). "
                         "Check JIRA_EMAIL and JIRA_TOKEN in .env.")
    if resp.status_code == 404:
        raise SystemExit(f"Jira returned 404 for {resp.request.url}. Check JIRA_URL in .env.")
    if resp.status_code != 200:
        raise SystemExit(f"Jira error {resp.status_code}: {resp.text}")
    return resp.json()


def search_issues(client, jql):
    """All issues matching the JQL query (the new endpoint pages with nextPageToken)."""
    issues, token = [], None
    while True:
        body = {"jql": jql, "fields": FIELDS, "maxResults": 100}
        if token:
            body["nextPageToken"] = token
        data = check(client.post("/rest/api/3/search/jql", json=body))
        issues += data.get("issues", [])
        token = data.get("nextPageToken")
        if not token or data.get("isLast"):
            return issues


def get_changelog(client, key):
    """Every recorded change to one issue, oldest first."""
    entries, start = [], 0
    while True:
        data = check(client.get(f"/rest/api/3/issue/{key}/changelog",
                                params={"startAt": start, "maxResults": 100}))
        values = data.get("values", [])
        entries += values
        start += len(values)
        if data.get("isLast", True) or not values:
            return entries


def adf_text(node):
    """Flatten Atlassian Document Format (Jira's rich text JSON) into plain text."""
    if not node:
        return ""
    if node.get("type") == "text":
        return node.get("text", "")
    if node.get("type") == "hardBreak":
        return "\n"
    inner = "".join(adf_text(child) for child in node.get("content", []))
    block = node.get("type") in ("paragraph", "heading", "listItem", "codeBlock", "blockquote")
    return inner.strip() + "\n\n" if block else inner


def name(user):
    return (user or {}).get("displayName") or "Unassigned"


def issue_doc(issue, changelog, site):
    f = issue["fields"]
    key = issue["key"]
    facts = [f"Issue {key}: {f.get('summary', '')}.",
             f"Status: {(f.get('status') or {}).get('name', 'Unknown')}.",
             f"Priority: {(f.get('priority') or {}).get('name', 'None')}.",
             f"Assignee: {name(f.get('assignee'))}.",
             f"Due: {f.get('duedate') or 'no due date'}."]
    if f.get("labels"):
        facts.append(f"Labels: {', '.join(f['labels'])}.")
    parts = [" ".join(facts)]

    description = re.sub(r"\n{3,}", "\n\n", adf_text(f.get("description"))).strip()
    if description:
        parts.append(description)

    # The change history is what answers "which deadlines changed, and when?"
    for entry in changelog:
        when = entry.get("created", "")[:10]
        for item in entry.get("items", []):
            field = "due date" if item.get("field") == "duedate" else item.get("field", "field")
            before = item.get("fromString") or "empty"
            after = item.get("toString") or "empty"
            parts.append(f"{when}: {key} {field} changed from {before} to {after} "
                         f"by {name(entry.get('author'))}.")

    for comment in (f.get("comment") or {}).get("comments", []):
        text = adf_text(comment.get("body")).strip()
        if text:
            parts.append(f"Comment by {name(comment.get('author'))} on "
                         f"{comment.get('created', '')[:10]}: {text}")

    header = (f"title: {key} {f.get('summary', '')}\n"
              f"author: {name(f.get('reporter'))}\n"
              f"date: {(f.get('updated') or '')[:10]}\n"
              f"url: {site}/browse/{key}\n\n")
    return header + "\n\n".join(parts) + "\n"


def main():
    site = os.getenv("JIRA_URL", "").rstrip("/")
    jql = os.getenv("JIRA_JQL", "project = PX ORDER BY key")
    client = make_client()
    issues = search_issues(client, jql)
    if not issues:
        raise SystemExit(f"No issues matched: {jql}  (set JIRA_JQL in .env if your "
                         "project key is not PX)")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for old in OUT_DIR.glob("*.md"):   # replace the previous sync (and the sample files)
        old.unlink()

    for issue in issues:
        changelog = get_changelog(client, issue["key"])
        (OUT_DIR / f"{issue['key']}.md").write_text(issue_doc(issue, changelog, site),
                                                     encoding="utf-8")
        changes = sum(len(entry.get("items", [])) for entry in changelog)
        print(f"  {issue['key']:8s} {issue['fields'].get('summary', '')} "
              f"({changes} change{'' if changes == 1 else 's'} in history)")
    print(f"Wrote {len(issues)} files to {OUT_DIR}. Next: python ingest.py")


if __name__ == "__main__":
    main()