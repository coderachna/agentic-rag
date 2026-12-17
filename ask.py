import os
os.environ["HF_HUB_OFFLINE"] = "1"   # model is already downloaded, skip online checks

import re
import sys
from qdrant_client import QdrantClient
from qdrant_client.models import FieldCondition, Filter, MatchAny
from rank_bm25 import BM25Okapi
from sentence_transformers import SentenceTransformer
from llm import chat
from conflicts import describe, find_conflicts

COLLECTION = "project_x"

embedder = SentenceTransformer("BAAI/bge-small-en-v1.5")
client = QdrantClient(path="qdrant_data")

# Load every chunk once to build the keyword (BM25) index
all_chunks = [p.payload for p in client.scroll(COLLECTION, limit=10_000)[0]]


def tokenize(text):
    return re.findall(r"[a-z0-9]+", text.lower())


bm25 = BM25Okapi([tokenize(c["text"]) for c in all_chunks])


def chunk_id(c):
    return f"{c['file']}#{c['chunk']}"


def dense_search(question, k=10, sources=None):
    """Search by meaning (embeddings). sources=["jira", ...] limits where to look."""
    q_vec = embedder.encode(question, normalize_embeddings=True).tolist()
    only = (Filter(must=[FieldCondition(key="source", match=MatchAny(any=sources))])
            if sources else None)
    hits = client.query_points(COLLECTION, query=q_vec, query_filter=only, limit=k).points
    return [h.payload for h in hits]


def keyword_search(question, k=10, sources=None):
    """Search by exact words (BM25). Chunks with zero matching words are dropped."""
    scores = bm25.get_scores(tokenize(question))
    ranked = sorted(zip(scores, all_chunks), key=lambda x: x[0], reverse=True)
    hits = [c for score, c in ranked if score > 0 and (not sources or c["source"] in sources)]
    return hits[:k]


def rrf(rankings, k=60):
    """Reciprocal Rank Fusion: merge ranked lists using positions, not raw scores."""
    scores, chunks = {}, {}
    for ranking in rankings:
        for rank, c in enumerate(ranking):
            scores[chunk_id(c)] = scores.get(chunk_id(c), 0) + 1 / (k + rank + 1)
            chunks[chunk_id(c)] = c
    best = sorted(chunks, key=lambda cid: scores[cid], reverse=True)
    return [(scores[cid], chunks[cid]) for cid in best]


def retrieve(question, top_n=4, sources=None, verbose=True):
    dense = dense_search(question, sources=sources)
    keyword = keyword_search(question, sources=sources)
    if verbose:
        print("Dense top 4:  ", [chunk_id(c) for c in dense[:4]])
        print("Keyword top 4:", [chunk_id(c) for c in keyword[:4]])
    return rrf([dense, keyword])[:top_n]


def format_evidence(hits):
    return "\n\n".join(
        f"[{i}] ({c['source']} | {c['title']} | last updated {c['date']})\n{c['text']}"
        for i, (score, c) in enumerate(hits, 1))


def print_sources(hits):
    print("Sources:")
    for i, (score, c) in enumerate(hits, 1):
        print(f"  [{i}] {c['source']} | {c['title']} (chunk {c['chunk']}, {c['date']})")
        if c.get("url"):                      # show a link for sources that have one
            print(f"       {c['url']}")


ANSWER_PROMPT = """Answer using ONLY the numbered evidence.
End every sentence with its citation, like [1] or [2].
Only cite a source for a sentence if that source itself states the fact.
If the evidence does not contain the answer, say "Not found in the sources."
Each source shows its date (last updated). If sources disagree about the same thing,
do not merge them: report what each source says, with its date, and say which is newer."""

VERIFY_PROMPT = """You are a strict fact checker. You get numbered evidence and a draft answer.
Check every sentence of the draft:
1. For each citation [n], does source [n] itself state that fact? If not, remove that citation.
2. If no remaining citation supports the sentence, rewrite it so it matches what the sources say, or delete it.
3. If sources disagree about the same thing, the answer must say so explicitly,
   giving each version with its source number and date, newest first.
Do not add facts that are not in the evidence.
Return ONLY the corrected answer, with citations. No notes about what you changed."""


CONFLICT_RULES = """
KNOWN CONFLICTS (found by comparing the sources in code; these are certain):
{conflicts}
For each known conflict: state it once, in the most relevant part of the answer, giving both
values with their source numbers and dates, and say which source is newer. Never state either
value somewhere else as if it were the only truth."""


def answer_and_verify(question, hits, extra_instructions="", show_draft=False):
    """Draft an answer from numbered evidence, then fact-check it. Returns the final text."""
    evidence = format_evidence(hits)
    conflicts = describe(find_conflicts(hits))     # disagreements between sources, found in code
    rules = CONFLICT_RULES.format(conflicts=conflicts) if conflicts else ""
    if conflicts:
        print(f"CONFLICTS\n{conflicts}")
    draft = chat(ANSWER_PROMPT + extra_instructions + rules,
                 f"Evidence:\n{evidence}\n\nQuestion: {question}")
    final = chat(VERIFY_PROMPT + rules
                 + ("\nAlso check that every known conflict is stated and no sentence contradicts it."
                    if conflicts else ""),
                 f"Evidence:\n{evidence}\n\nQuestion: {question}\n\nDraft answer:\n{draft}")
    if show_draft:
        print(f"\nDraft (before verification):\n{draft}")
    return final


def ask(question, show_draft=False):
    hits = retrieve(question)
    answer = answer_and_verify(question, hits, show_draft=show_draft)
    print(f"\nQ: {question}\n{answer}")
    print_sources(hits)
    return answer, hits


if __name__ == "__main__":                    # only when run as: python ask.py ...
    show = "--draft" in sys.argv
    args = [a for a in sys.argv[1:] if a != "--draft"]
    if args:
        ask(" ".join(args), show)
    else:
        while True:
            question = input("\nAsk a question (press Enter to quit): ").strip()
            if not question:
                break
            ask(question, show)
    client.close()