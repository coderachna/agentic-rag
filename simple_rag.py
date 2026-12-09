from dotenv import load_dotenv
import litellm
from litellm import completion
from sentence_transformers import SentenceTransformer, util

load_dotenv()
litellm.drop_params = True
LLM_MODEL = "gemini/gemini-3.5-flash-lite"

# Fake "Project X" data. Later this comes live from Gmail, Notion and Jira.
documents = [
    {"source": "gmail", "title": "Project X kickoff", "date": "2026-10-06",
     "text": "The goal of Project X is to expand our payments app into Bangladesh and Sri Lanka. "
             "Target: 50,000 active users within six months. Public beta planned for December 10."},
    {"source": "notion", "title": "Project X Hub - Q4 plan", "date": "2026-10-08",
     "text": "8 key tasks are planned this quarter, including Bengali and Sinhala onboarding screens, "
             "bKash and LankaPay payment integrations, and partner bank compliance reviews."},
    {"source": "jira", "title": "PX-14 Identity verification (Sri Lanka)", "date": "2026-11-19",
     "text": "Status: Blocked. The KYC vendor has not provided sandbox credentials. "
             "Due date changed from Dec 1 to Dec 8."},
    {"source": "jira", "title": "PX-21 Public beta release", "date": "2026-11-20",
     "text": "Due date changed from Dec 10 to Dec 17 because PX-14 slipped by one week."},
    {"source": "gmail", "title": "Team lunch", "date": "2026-11-21",
     "text": "Team lunch is on Friday at 1 pm at the usual place."},
]

embedder = SentenceTransformer("BAAI/bge-small-en-v1.5")
doc_vecs = embedder.encode([d["text"] for d in documents], normalize_embeddings=True)


def retrieve(question, k=3):
    q_vec = embedder.encode(question, normalize_embeddings=True)
    scores = util.cos_sim(q_vec, doc_vecs)[0].tolist()
    ranked = sorted(zip(scores, documents), key=lambda x: x[0], reverse=True)
    return ranked[:k]


SYSTEM = """Answer using ONLY the numbered evidence.
End every sentence with its citation, like [1] or [2].
If the evidence does not contain the answer, say "Not found in the sources."
If sources disagree, prefer the newer one and mention the disagreement."""


def ask(question):
    hits = retrieve(question)
    evidence = "\n".join(f"[{i}] ({d['source']} | {d['title']} | {d['date']}) {d['text']}"
                         for i, (score, d) in enumerate(hits, 1))
    response = completion(model=LLM_MODEL, messages=[
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"Evidence:\n{evidence}\n\nQuestion: {question}"},
    ])
    print(f"\nQ: {question}\n{response.choices[0].message.content}\nSources:")
    for i, (score, d) in enumerate(hits, 1):
        print(f"  [{i}] {score:.3f}  {d['source']} | {d['title']}")


ask("Which deadlines changed and why?")
ask("What is the goal of Project X?")
ask("What is the project budget?")
ask("When is the public beta?")  