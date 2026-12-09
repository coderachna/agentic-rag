import os, time
os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
os.environ["HF_HUB_OFFLINE"] = "1"

t = time.time()
def step(name):
    global t
    print(f"{name:28s} {time.time() - t:5.1f} s")
    t = time.time()

import torch;                                          step("import torch")
from sentence_transformers import SentenceTransformer; step("import sentence-transformers")
import litellm
from litellm import completion;                        step("import litellm")
from qdrant_client import QdrantClient;                step("import qdrant")
model = SentenceTransformer("BAAI/bge-small-en-v1.5"); step("load embedding model")
model.encode("Which deadlines changed?");              step("embed one question")
from dotenv import load_dotenv
load_dotenv()
litellm.drop_params = True
completion(model="gemini/gemini-3.5-flash-lite",
           messages=[{"role": "user", "content": "Say hi"}]); step("one LLM call")
completion(model="gemini/gemini-3.5-flash-lite",
           messages=[{"role": "user", "content": "Say hi"}]); step("second LLM call")