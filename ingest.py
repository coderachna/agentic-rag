import shutil
import uuid
from pathlib import Path
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams
from sentence_transformers import SentenceTransformer

COLLECTION = "project_x"


def parse_file(path):
    """Split a file into its header (title/author/date/url) and its body text."""
    meta, body_lines = {}, []
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition(":")
        if not body_lines and sep and key.strip() in ("title", "author", "date", "url"):
            meta[key.strip()] = value.strip()
        else:
            body_lines.append(line)
    return meta, "\n".join(body_lines).strip()


def chunk_text(text, max_words=120):
    """Group paragraphs into chunks of at most ~max_words words."""
    chunks, current = [], []
    for para in text.split("\n\n"):
        words = para.split()
        if current and len(current) + len(words) > max_words:
            chunks.append(" ".join(current))
            current = []
        current += words
    if current:
        chunks.append(" ".join(current))
    return chunks


# 1. Read every file and split it into chunks
records = []
for path in sorted(Path("data").glob("*/*.md")):
    meta, body = parse_file(path)
    for i, chunk in enumerate(chunk_text(body)):
        records.append({
            "source": path.parent.name,          # gmail / notion / jira
            "file": path.name,
            "chunk": i,
            "title": meta.get("title", path.stem),
            "date": meta.get("date", ""),
            "url": meta.get("url", ""),          # link back to the original (Notion pages)
            "text": chunk,
        })
print(f"Read {len(records)} chunks")

# 2. Embed all chunks
embedder = SentenceTransformer("BAAI/bge-small-en-v1.5")
vectors = embedder.encode([r["text"] for r in records], normalize_embeddings=True)

# 3. Store them in Qdrant, starting from an empty database.
# Delete the folder BEFORE opening Qdrant: on Windows, Qdrant's own
# delete_collection silently fails to remove its open database file,
# so chunks from deleted documents would survive.
if Path("qdrant_data").exists():
    shutil.rmtree("qdrant_data")
client = QdrantClient(path="qdrant_data")
client.create_collection(COLLECTION, vectors_config=VectorParams(
    size=len(vectors[0]), distance=Distance.COSINE))
client.upsert(COLLECTION, points=[
    PointStruct(id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{r['file']}#{r['chunk']}")),
                vector=v.tolist(), payload=r)
    for r, v in zip(records, vectors)
])
print(f"Stored {len(records)} chunks in Qdrant")
client.close()