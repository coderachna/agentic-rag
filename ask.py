import os
os.environ["HF_HUB_OFFLINE"] = "1"   # model is already downloaded, skip online checks

import re
import sys
from qdrant_client import QdrantClient
from rank_bm25 import BM25Okapi
from sentence_transformers import SentenceTransformer
from llm import chat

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


def dense_search(question, k=10):
    """Search by meaning (embeddings)."""
    q_vec = embedder.encode(question, normalize_embeddings=True).tolist()
    return [h.payload for h in client.query_points(COLLECTION, query=q_vec, limit=k).points]


def keyword_search(question, k=10):
    """Search by exact words (BM25). Chunks with zero matching words are dropped."""
    scores = bm25.get_scores(tokenize(question))
    ranked = sorted(zip(scores, all_chunks), key=lambda x: x[0], reverse=True)
    return [c for score, c in ranked[:k] if score > 0]


def rrf(rankings, k=60):
    """Reciprocal Rank Fusion: merge ranked lists using positions, not raw scores."""
    scores, chunks = {}, {}
    for ranking in rankings:
        for rank, c in enumerate(ranking):
            scores[chunk_id(c)] = scores.get(chunk_id(c), 0) + 1 / (k + rank + 1)
            chunks[chunk_id(c)] = c
    best = sorted(chunks, key=lambda cid: scores[cid], reverse=True)
    return [(scores[cid], chunks[cid]) for cid in best]


def retrieve(question, top_n=4):
    dense = dense_search(question)
    keyword = keyword_search(question)
    print("Dense top 4:  ", [chunk_id(c) for c in dense[:4]])
    print("Keyword top 4:", [chunk_id(c) for c in keyword[:4]])
    return rrf([dense, keyword])[:top_n]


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


def ask(question):
    hits = retrieve(question)
    evidence = "\n\n".join(
        f"[{i}] ({c['source']} | {c['title']} | last updated {c['date']})\n{c['text']}"
        for i, (score, c) in enumerate(hits, 1))

    # Step 1: generate a draft answer from the evidence
    draft = chat(ANSWER_PROMPT, f"Evidence:\n{evidence}\n\nQuestion: {question}")

    # Step 2: a second call checks every sentence against its cited sources
    answer = chat(VERIFY_PROMPT,
                  f"Evidence:\n{evidence}\n\nQuestion: {question}\n\nDraft answer:\n{draft}")

    if "--draft" in sys.argv:                 # optional: see what the verifier changed
        print(f"\nDraft (before verification):\n{draft}")
    print(f"\nQ: {question}\n{answer}\nSources:")
    for i, (score, c) in enumerate(hits, 1):
        print(f"  [{i}] rrf={score:.4f}  {c['source']} | {c['title']} (chunk {c['chunk']}, {c['date']})")
        if c.get("url"):                      # show a link for sources that have one
            print(f"       {c['url']}")


args = [a for a in sys.argv[1:] if a != "--draft"]
if args:
    ask(" ".join(args))
else:
    while True:
        question = input("\nAsk a question (press Enter to quit): ").strip()
        if not question:
            break
        ask(question)
client.close()