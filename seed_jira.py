"""Create the Project X issues in your Jira space, with real change history.

Run once. It creates 3 issues, then changes due dates and statuses and adds
comments, so Jira records a changelog just as if a team had worked on them.
All issues get the label "project-x", so sync_jira.py can pick only these.

Usage:
    python seed_jira.py
"""
import os

import httpx
from dotenv import load_dotenv

load_dotenv()
PROJECT = os.getenv("JIRA_PROJECT", "KAN")
LABEL = "project-x"

ISSUES = [
    {"summary": "bKash payment rail integration",
     "description": "Integrate bKash payment rail for Bangladesh. "
                    "Webhook signature verification is failing in sandbox.",
     "due": "2026-11-30", "status": "In Progress"},
    {"summary": "Identity verification for Sri Lanka",
     "description": "Integrate KYC vendor for Sri Lanka identity verification.",
     "due": "2026-12-01", "new_due": "2026-12-08", "status": "Blocked",
     "comment": "Vendor has not sent sandbox credentials yet."},
    {"summary": "Public beta release",
     "description": "Public beta for Bangladesh and Sri Lanka. "
                    "Depends on identity verification and bKash.",
     "due": "2026-12-10", "new_due": "2026-12-17",
     "comment": "Identity verification slipped a week, so the beta moves too."},
]


def adf(text):
    """Plain text -> Atlassian Document Format, the JSON Jira uses for rich text."""
    return {"type": "doc", "version": 1,
            "content": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}]}


def make_client(transport=None):
    site = os.getenv("JIRA_URL", "").rstrip("/")
    email, token = os.getenv("JIRA_EMAIL", ""), os.getenv("JIRA_TOKEN", "")
    if not (site and email and token):
        raise SystemExit("Add JIRA_URL, JIRA_EMAIL and JIRA_TOKEN to your .env file.")
    transport = transport or httpx.HTTPTransport(local_address="0.0.0.0")  # IPv4 fix
    return httpx.Client(base_url=site, auth=(email, token), timeout=30, transport=transport,
                        headers={"Accept": "application/json"})


def check(resp, what):
    if resp.status_code in (401, 403):
        raise SystemExit(f"Jira rejected the login ({resp.status_code}) while trying to {what}. "
                         "Check JIRA_EMAIL and JIRA_TOKEN in .env.")
    if resp.status_code not in (200, 201, 204):
        raise SystemExit(f"Could not {what}: Jira error {resp.status_code}: {resp.text}")
    return resp.json() if resp.content else {}


def task_type(client):
    """The id of the 'Task' issue type in this project (or the first normal type)."""
    project = check(client.get(f"/rest/api/3/project/{PROJECT}"), f"find project {PROJECT}")
    types = [t for t in project.get("issueTypes", []) if not t.get("subtask")]
    if not types:
        raise SystemExit(f"Project {PROJECT} has no issue types I can use.")
    return next((t for t in types if t["name"].lower() == "task"), types[0])["id"]


def already_seeded(client):
    data = check(client.post("/rest/api/3/search/jql",
                             json={"jql": f"project = {PROJECT} AND labels = {LABEL}",
                                   "fields": ["summary"], "maxResults": 10}),
                 "check for existing issues")
    return [i["key"] for i in data.get("issues", [])]


def create_issue(client, type_id, item):
    fields = {"project": {"key": PROJECT}, "issuetype": {"id": type_id},
              "summary": item["summary"], "description": adf(item["description"]),
              "labels": [LABEL], "duedate": item["due"]}
    resp = client.post("/rest/api/3/issue", json={"fields": fields})
    if resp.status_code == 400 and "duedate" in resp.text:
        # Some projects don't allow a due date on the create screen: create, then set it.
        fields.pop("duedate")
        key = check(client.post("/rest/api/3/issue", json={"fields": fields}),
                    f"create '{item['summary']}'")["key"]
        set_due(client, key, item["due"])
        return key
    return check(resp, f"create '{item['summary']}'")["key"]


def set_due(client, key, due):
    resp = client.put(f"/rest/api/3/issue/{key}", json={"fields": {"duedate": due}})
    if resp.status_code == 400:
        print(f"    (Jira does not allow setting a due date on {key}; skipped)")
        return False
    check(resp, f"set the due date of {key}")
    return True


def move_to(client, key, status):
    """Move an issue to a status. Falls back to a label if the status doesn't exist."""
    options = check(client.get(f"/rest/api/3/issue/{key}/transitions"),
                    f"list transitions of {key}").get("transitions", [])
    match = next((t for t in options
                  if t.get("to", {}).get("name", "").lower() == status.lower()
                  or t.get("name", "").lower() == status.lower()), None)
    if match:
        check(client.post(f"/rest/api/3/issue/{key}/transitions",
                          json={"transition": {"id": match["id"]}}), f"move {key} to {status}")
        return status
    label = status.lower().replace(" ", "-")
    check(client.put(f"/rest/api/3/issue/{key}",
                     json={"update": {"labels": [{"add": label}]}}), f"label {key}")
    return f"label '{label}' (no {status} status in this project)"


def main(client=None):
    client = client or make_client()
    existing = already_seeded(client)
    if existing:
        raise SystemExit(f"Already done: {', '.join(existing)} exist with label {LABEL}. "
                         "Nothing to create. Next: python sync_jira.py")

    type_id = task_type(client)
    for item in ISSUES:
        key = create_issue(client, type_id, item)
        print(f"  created {key}  {item['summary']} (due {item['due']})")
        if item.get("new_due") and set_due(client, key, item["new_due"]):
            print(f"    due date changed {item['due']} -> {item['new_due']}")
        if item.get("status"):
            print(f"    status -> {move_to(client, key, item['status'])}")
        if item.get("comment"):
            check(client.post(f"/rest/api/3/issue/{key}/comment", json={"body": adf(item["comment"])}),
                  f"comment on {key}")
            print(f"    comment added")

    print(f"\nDone. Add this line to .env, then run python sync_jira.py:\n"
          f"JIRA_JQL=project = {PROJECT} AND labels = {LABEL} ORDER BY key")


if __name__ == "__main__":
    main()