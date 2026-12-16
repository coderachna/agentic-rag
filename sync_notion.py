"""Sync live Notion content into data/notion/ so ingest.py can index it.

Every page shared with the integration becomes one .md file.
Every database (data source) becomes one .md file listing all its rows,
one row per paragraph, e.g.
    Task: Sinhala onboarding screens | Status: In progress | Due: 2026-11-28 | Owner: Rachna

Usage:
    python sync_notion.py
    python ingest.py
"""
import os
import re
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv()
API = "https://api.notion.com/v1"
NOTION_VERSION = "2025-09-03"
OUT_DIR = Path("data/notion")


def make_client(transport=None):
    token = os.getenv("NOTION_TOKEN", "")
    if not token:
        raise SystemExit("NOTION_TOKEN is missing. Add it to your .env file.")
    # Same IPv4 fix as llm.py: IPv6 connections hang on this network.
    transport = transport or httpx.HTTPTransport(local_address="0.0.0.0")
    return httpx.Client(base_url=API, timeout=30, transport=transport, headers={
        "Authorization": f"Bearer {token}",
        "Notion-Version": NOTION_VERSION,
    })


def check(resp):
    if resp.status_code == 401:
        raise SystemExit("Notion rejected the token (401). Check NOTION_TOKEN in .env.")
    if resp.status_code != 200:
        raise SystemExit(f"Notion error {resp.status_code}: {resp.text}")
    return resp.json()


def search_all(client, object_type):
    """Return every page or data source shared with the integration (handles paging)."""
    results, cursor = [], None
    while True:
        body = {"filter": {"property": "object", "value": object_type}, "page_size": 100}
        if cursor:
            body["start_cursor"] = cursor
        data = check(client.post("/search", json=body))
        results += data["results"]
        if not data.get("has_more"):
            return results
        cursor = data["next_cursor"]


def plain(rich_text):
    return "".join(part.get("plain_text", "") for part in rich_text or [])


def page_title(page):
    for prop in page.get("properties", {}).values():
        if prop.get("type") == "title":
            return plain(prop["title"]) or "Untitled"
    return "Untitled"


def property_text(prop):
    """Turn one Notion property value into readable text ('' if empty)."""
    kind = prop.get("type")
    value = prop.get(kind)
    if value is None:
        return ""
    if kind in ("title", "rich_text"):
        return plain(value)
    if kind in ("select", "status"):
        return value.get("name", "")
    if kind == "multi_select":
        return ", ".join(v.get("name", "") for v in value)
    if kind == "date":
        return value["start"] + (f" to {value['end']}" if value.get("end") else "")
    if kind == "people":
        return ", ".join(p.get("name") or p.get("person", {}).get("email", "") for p in value)
    if kind in ("number", "url", "email", "phone_number"):
        return str(value)
    if kind == "checkbox":
        return "Yes" if value else "No"
    return ""  # formulas, relations, files etc. are skipped for now


def row_line(page):
    """One database row as 'Name: value | Name: value', title first."""
    props = page.get("properties", {})
    ordered = sorted(props.items(), key=lambda kv: kv[1].get("type") != "title")
    parts = [f"{name}: {text}" for name, prop in ordered if (text := property_text(prop))]
    return " | ".join(parts)


def page_body(client, block_id):
    """Plain text of a page's blocks (headings, paragraphs, lists, to-dos...)."""
    lines, cursor = [], None
    while True:
        params = {"page_size": 100, **({"start_cursor": cursor} if cursor else {})}
        data = check(client.get(f"/blocks/{block_id}/children", params=params))
        for block in data["results"]:
            content = block.get(block["type"], {})
            text = plain(content.get("rich_text"))
            if not text:
                continue
            if block["type"] == "to_do":
                text = ("[x] " if content.get("checked") else "[ ] ") + text
            elif block["type"].startswith("heading"):
                text = text.upper()
            lines.append(text)
        if not data.get("has_more"):
            return "\n\n".join(lines)
        cursor = data["next_cursor"]


def parent_source_id(page):
    parent = page.get("parent", {})
    return parent.get("data_source_id") or parent.get("database_id")


def slug(text, notion_id):
    name = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "untitled"
    return f"{name}-{notion_id.replace('-', '')[:8]}.md"


def write_doc(notion_id, title, date, url, body):
    path = OUT_DIR / slug(title, notion_id)
    path.write_text(f"title: {title}\nauthor: Notion\ndate: {date}\nurl: {url}\n\n{body}\n",
                    encoding="utf-8")
    return path


def main():
    client = make_client()
    sources = {s["id"]: s for s in search_all(client, "data_source")}
    pages = search_all(client, "page")
    if not pages and not sources:
        raise SystemExit("Notion returned nothing. Open your page in Notion, click ... -> "
                         "Connections, and add your integration.")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for old in OUT_DIR.glob("*.md"):   # replace the previous sync (and the sample file)
        old.unlink()

    rows_by_source = {}
    written = 0
    for page in pages:
        source_id = parent_source_id(page)
        if source_id:                  # a row of a database
            rows_by_source.setdefault(source_id, []).append(page)
            continue
        body = page_body(client, page["id"])
        if body:
            write_doc(page["id"], page_title(page), page["last_edited_time"][:10], page["url"], body)
            written += 1
            print(f"  page      {page_title(page)}")

    for source_id, rows in rows_by_source.items():
        source = sources.get(source_id, {})
        title = plain(source.get("title")) or "Notion database"
        latest = max(r["last_edited_time"] for r in rows)[:10]
        url = source.get("url") or rows[0]["url"]
        lines = [row_line(r) for r in rows]
        body = f"{title} has {len(rows)} rows.\n\n" + "\n\n".join(lines)
        write_doc(source_id, title, latest, url, body)
        written += 1
        print(f"  database  {title} ({len(rows)} rows)")

    print(f"Wrote {written} files to {OUT_DIR}. Next: python ingest.py")


if __name__ == "__main__":
    main()