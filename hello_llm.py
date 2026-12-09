from dotenv import load_dotenv
import litellm
from litellm import completion

load_dotenv()                 # reads your API key from .env
litellm.drop_params = True    # ignore settings a model doesn't support

response = completion(
    model="gemini/gemini-3.5-flash-lite",
    temperature=0.1,
    messages=[
        {"role": "system", "content": "You are a helpful project assistant. Be brief."},
        {"role": "user", "content": "What is the current status of Project X?"},
    ],
)
print(response.choices[0].message.content)