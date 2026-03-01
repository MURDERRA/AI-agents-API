from openai import OpenAI

OPENAI_API_KEY = ""

text = "Write a short bedtime story about a unicorn."
client = OpenAI(api_key=OPENAI_API_KEY)
response = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{
        "role": "user",
        "content": text
    }],
)

print(response.output_text)
