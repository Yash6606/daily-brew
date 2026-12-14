# AI_NOTES.md — Mistakes Caught & Decisions Made

## 3 Places Where the AI Got Something Wrong or Sub-Optimal (and How I Caught & Fixed Them)

### 1. Used only exact-match caching — missed paraphrased questions
- **What went wrong:** The AI initially built only an exact normalized response cache (`cache.json`), so asking the same question in a slightly different way (e.g., *"How do I make cold brew at home?"* vs. *"how to make brew"* vs. *"best way to make brew"*) kept calling the LLM again and again instead of reusing the cached answer.
- **How I caught it:** Testing natural rewordings in the live chatbot and checking the metadata pill below each reply (`openai/gpt-oss-20b` instead of cache hit).
- **How I fixed it:** Added a **guarded semantic cache** (`semantic_cache.json`) reusing our existing `fastembed` ONNX vectors — calibrated threshold (`0.84`), **7-day TTL**, **LRU eviction (cap 500)**, and safety guardrails (skipping follow-ups, medical queries, numbers/coupon codes, and mismatched product/flavour words). Paraphrases now return at **`0` tokens, `0.00 s`**.

### 2. Built a completely stateless chatbot with no conversation memory
- **What went wrong:** The AI initially sent every chat message as a single isolated turn with zero history, so natural follow-ups (like *"How much caffeine is in Classic Cold Brew?"* → *"And what about Hazelnut?"*) had no context from the previous message.
- **How I caught it:** Asking follow-up questions in the live chatbot and noticing it couldn't connect them to the previous turn.
- **How I fixed it:** Added a **last-5-turns sliding window memory** (`chatHistory`, max 10 messages) with follow-up retrieval enrichment (`last_user + current_question`), while **skipping global cache** on context-dependent follow-ups so `"And what about Hazelnut?"` never pollutes the shared cache.

### 3. Hidden reasoning tokens truncated replies & poisoned `cache.json`
- **What went wrong:** `openai/gpt-oss-20b` / `120b` spent part of `max_tokens=220` on hidden internal reasoning tokens, cutting visible replies off mid-sentence (e.g., *"...while the Decaf Instant"* and *"...Coarse ("*). Worse, `cache.json` saved those broken replies and kept re-serving them.
- **How I caught it:** Live testing `"products"` and `"lowest caffeine"` queries in the chatbot UI and inspecting `brew_buddy/cache.json`.
- **How I fixed it:** Kept `max_tokens=220`, added `reasoning_effort="low"` for `gpt-oss` models, tightened `SYSTEM_PROMPT` to 1–2 short complete sentences, cleared the stale cache, and added a **`finish_reason != "length"` guard** so truncated answers can never be cached again.

*(Other real bugs caught during testing: regex `\b` missing `"pregnancy"`, `"heart problem"` slipping past `heart condition`, duplicate `"kitne"` key in `HINGLISH_MAP`, `"my dilevry is not recivef"` typo missing order bypass — fixed with `difflib` fuzzy matching — and `"how to order"` falsely triggering the ticket button.)*

---

## 1 Decision I Made Against the AI's Suggestion

### Refused raising `max_tokens=220 → 600`
- **AI's suggestion:** Raise `max_tokens` from `220` to `600` to stop truncated replies.
- **My decision:** I pushed back and asked to **make the model answer completely inside `220` tokens** instead — higher output limits just hide bloat and multiply cost (since output tokens cost 4–5× more than input tokens).
- **Result:** Adding `reasoning_effort="low"` + a concise 1–2 sentence prompt + the `finish_reason != "length"` cache guard fixed truncation **and** cut average output tokens by **61%** (`99.2` → **`38.7`**), lowering estimated paid cost from **₹5.86 → ₹3.62 / 1,000 Qs** (**96.8% cheaper** than baseline!).
