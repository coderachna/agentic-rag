import re
import sys
from dotenv import load_dotenv
import litellm
from litellm import completion
from qdrant_client import QdrantClient
from rank_bm25 import BM25Okapi
from sentence_transformers import SentenceTransformer
import os
os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"  # use LiteLLM's built-in price list, no download
os.environ["HF_HUB_OFFLINE"] = "1"                   # model is already downloaded, skip online checks
load_dotenv()
litellm.drop_params = True
LLM_MODEL = "gemini/gemini-3.5-flash-lite"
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


SYSTEM = """Answer using ONLY the numbered evidence.
End every sentence with its citation, like [1] or [2].
If the evidence does not contain the answer, say "Not found in the sources."
If sources disagree, prefer the newer one and mention the disagreement."""


def ask(question):
    hits = retrieve(question)
    evidence = "\n\n".join(
        f"[{i}] ({c['source']} | {c['title']} | {c['date']})\n{c['text']}"
        for i, (score, c) in enumerate(hits, 1))
    response = completion(model=LLM_MODEL, messages=[
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"Evidence:\n{evidence}\n\nQuestion: {question}"},
    ])
    print(f"\nQ: {question}\n{response.choices[0].message.content}\nSources:")
    for i, (score, c) in enumerate(hits, 1):
        print(f"  [{i}] rrf={score:.4f}  {c['source']} | {c['title']} (chunk {c['chunk']})")


if len(sys.argv) > 1:
    ask(" ".join(sys.argv[1:]))
else:
    while True:
        question = input("\nAsk a question (press Enter to quit): ").strip()
        if not question:
            break
        ask(question)
client.close()