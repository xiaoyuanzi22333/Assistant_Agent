import openai
import flask
from dotenv import load_dotenv
load_dotenv()
import os

API_KEY = os.getenv("OPENROUTER_API_KEY")

client = openai.OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=API_KEY
)

response = client.chat.completions.create(
    # model="openrouter/free",
    model="google/gemini-2.5-pro",
    messages=[
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "Tell me who are you?"}
    ]
)

print(response.choices[0].message.content)