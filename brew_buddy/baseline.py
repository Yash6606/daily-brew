# baseline.py: the naive version. Sends the WHOLE knowledge base every time.
import glob
import json
import os
import time
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).parent
load_dotenv(BASE_DIR.parent / ".env")

BIG_MODEL = os.getenv("BIG_MODEL", "openai/gpt-oss-120b")


def load_kb():
    text = ""
    for path in sorted(glob.glob(str(BASE_DIR / "kb" / "*"))):
        with open(path, encoding="utf-8") as f:
            text += f.read() + "\n"
    return text


SYSTEM_PROMPT = """You are Brew Buddy, the friendly assistant for Daily Brew coffee.
Answer ONLY using the knowledge base below. If the answer is not in it, say you are not sure and offer to connect the customer to the support team.
Never give medical advice.

KNOWLEDGE BASE:
{kb}
"""


def call_llm(system, user, model=None):
    """Calls Groq API and returns: (answer_text, input_tokens, output_tokens)."""
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key or api_key == "your_groq_api_key_here":
        raise RuntimeError(
            "GROQ_API_KEY not set. Copy .env.example to .env and add your free Groq key."
        )

    from groq import Groq

    client = Groq(api_key=api_key)
    chosen_model = model or BIG_MODEL
    resp = client.chat.completions.create(
        model=chosen_model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        temperature=0.2,
        max_tokens=300,
    )
    text = resp.choices[0].message.content.strip()
    tok_in = resp.usage.prompt_tokens if resp.usage else 0
    tok_out = resp.usage.completion_tokens if resp.usage else 0
    return text, tok_in, tok_out


def answer(question):
    kb = load_kb()
    start = time.time()
    text, tok_in, tok_out = call_llm(SYSTEM_PROMPT.format(kb=kb), question)
    return {
        "question": question,
        "answer": text,
        "model_used": BIG_MODEL,
        "input_tokens": tok_in,
        "output_tokens": tok_out,
        "latency_s": round(time.time() - start, 2),
    }


if __name__ == "__main__":
    eval_path = BASE_DIR / "eval" / "questions.txt"
    questions = [
        q.strip() for q in open(eval_path, encoding="utf-8") if q.strip()
    ]
    results = [answer(q) for q in questions]
    out_path = BASE_DIR / "results_baseline.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print("done:", len(results), "questions ->", out_path)
