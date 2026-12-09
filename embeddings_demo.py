from sentence_transformers import SentenceTransformer, util

model = SentenceTransformer("BAAI/bge-small-en-v1.5")   # small, free, runs on your laptop

question = "Which deadlines moved?"
documents = [
    "PX-14 due date changed from Dec 1 to Dec 8 because of a vendor delay.",
    "The Bengali onboarding screens are done.",
    "Team lunch is on Friday at 1 pm.",
    "The public beta has been pushed back by one week.",
]

q_vec = model.encode(question, normalize_embeddings=True)
d_vecs = model.encode(documents, normalize_embeddings=True)

print("Each text becomes", len(q_vec), "numbers. First five:", q_vec[:5].round(3))
for doc, score in sorted(zip(documents, util.cos_sim(q_vec, d_vecs)[0].tolist()),
                         key=lambda x: x[1], reverse=True):
    print(f"{score:.3f}  {doc}")