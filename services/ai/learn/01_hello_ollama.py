"""Step 1: an LLM is just an HTTP call. Measure cold load vs generation speed.

Run from services/ai:  uv run python learn/01_hello_ollama.py
Try another model:     $env:CHAT_MODEL="qwen2.5:3b-instruct"; uv run python learn/01_hello_ollama.py
"""
import os
import time

import ollama

MODEL = os.getenv("CHAT_MODEL", "phi3:latest")
PROMPT = "In one sentence, what is a credit card joining fee?"

start = time.time()
try:
    res = ollama.chat(
        model=MODEL,
        messages=[{"role": "user", "content": PROMPT}],
        options={"temperature": 0},
    )
except ConnectionError:
    print("LLM unavailable -> this is where our fallback would kick in")
    raise SystemExit(1)

print(res.message.content)
ns = 1e9
print(f"\nmodel:       {MODEL}")
print(f"wall time:   {time.time() - start:.1f}s")
print(f"model load:  {res.load_duration / ns:.1f}s")
print(
    f"generation:  {res.eval_duration / ns:.1f}s for {res.eval_count} tokens "
    f"({res.eval_count / (res.eval_duration / ns):.1f} tokens/s)"
)
