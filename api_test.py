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
    model="openrouter/free",
    messages=[
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "What is the capital of France?"}
    ]
)

print(response.choices[0].message.content)