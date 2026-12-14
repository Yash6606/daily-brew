# AGENTS.md — AI Tool Instructions for Daily Brew

## Project Structure
- `app.py` — Unified Flask server connecting:
  - `/` — Boutique Café Storefront (**Part A**: JSON-driven products, config-driven auto-hiding offer banner, mobile-first 375 px, cart & real SQLite checkout, Login/Sign Up with demo accounts)
  - `/chat` — **Brew Buddy** AI Assistant + **My Tickets** (also embedded as a right-side popup widget inside `/`; strictly scoped to the logged-in user's own tickets)
  - `/support` — **Support Team Desk** (**Part C**: protected by `team1` role; 3 tabs: **Chatbot Tickets**, **Order Management**, and **Offer Banner** config editor)
- `part_a/data/` — 7 product JSON files (`classic-cold-brew.json`, `hazelnut-cold-brew.json`, `vanilla-cold-brew.json`, `arabica-beans-250g.json`, `dark-roast-beans-250g.json`, `instant-classic-100g.json`, `instant-decaf-100g.json`) + `offer.config.json` (auto-hides outside `start_date`..`end_date`).
- `static/images/` — 4 editorial coffee photographs (`hero.jpg`, `cold_brew.jpg`, `coffee_beans.jpg`, `instant_coffee.jpg`).
- `brew_buddy/kb/` — Curated **30 KB entries** (`kb-001.yaml`–`kb-030.yaml`); `kb-001`–`kb-005` are verbatim from the assignment PDF.
- `brew_buddy/vector_store.py` — Lightweight FAISS `IndexFlatIP` vector store using `fastembed` (ONNX, no PyTorch) + pre-built `kb.index` (45 KB, 30 vectors).
- `brew_buddy/optimized.py` — Cost-optimized Brew Buddy:
  - Rule-based zero-LLM bypass (ticket updates, order/delivery/complaint queries + fuzzy typo matching via `difflib`, clear off-topic refusals)
  - Two-layer cache: exact normalized (`cache.json`) + guarded semantic cache (`semantic_cache.json`, 7-day TTL, LRU cap 500, product-keyword & no-numbers/no-medical guardrails)
  - Hybrid BM25 + FAISS retrieval (RRF, top 3 of 30 entries) with Hinglish expansion
  - 2-model routing (`openai/gpt-oss-20b` small / `openai/gpt-oss-120b` big) with `reasoning_effort="low"` & `finish_reason != "length"` guard
  - Last-5-turns sliding window memory (skips global cache on follow-ups)
- `brew_buddy/baseline.py` — Naive starter baseline (loads full KB, big model). **Do not delete or weaken.**
- `brew_buddy/evaluate.py` — Compares baseline vs. optimized with token counts, latency, and paid-model cost projections.
- `brew_buddy/config/markets.json` — Bonus Dubai (`AE`) multi-country config.
- `part_c/seed_data.py` — Preserves exact starter CSV rows (`DB10231`–`DB10234`, `T501`–`T502`), generates 1,000 orders using only the 7 shop products, and keeps exact **10 delayed orders** (`>7d` shipped, not delivered).
- `part_c/db.py` — SQLite schema + B-tree indexes (`customer_phone`, `awb`, `status`, `(customer_phone, status)`), hashed user auth (`werkzeug.security`), order management (`in queue`, `packed`, `shipped`, `delivered`, `returned`), and ticket conversation history.
- `templates/` — `store.html`, `chatbot.html`, `support.html`.
- `ai-logs/session_transcript.md` — Exported AI session transcript.
- `AI_NOTES.md` — Real bugs caught & fixed + engineering decisions made against AI suggestions.

## Commands to Run
```bash
pip install -r requirements.txt
copy .env.example .env            # Add free GROQ_API_KEY from https://console.groq.com/keys
python brew_buddy/build_kb.py     # Rebuild curated 30 KB entries (kb-001..kb-030)
python brew_buddy/vector_store.py # Rebuild pre-built FAISS index (kb.index)
python part_c/seed_data.py        # Generate 1,000 orders (10 delayed) + tickets CSVs
python part_c/db.py               # Build indexed SQLite DB + demo users & tickets
python app.py                     # Run Storefront (/), Chat (/chat), Support Desk (/support)
```

## Demo Login Accounts
- Customers: `user1 / user1` (Asha R), `user2 / user2` (Rohit K), `user3 / user3` (Meera S)
- Support Team: `team1 / team1` (unlocks `/support`)

## Conventions
- Python 3.11+, minimal dependencies (`flask`, `groq`, `python-dotenv`, `faiss-cpu`, `fastembed`).
- Plain HTML, CSS, vanilla JS — zero frontend build step.
- Editorial specialty-coffee UI (no emojis, clean SVG icons, mobile-first at 375 px).
- Simple, readable functions easy to explain in a 60-minute live round.

## What NOT To Do
- Never hardcode or commit API keys (`.env` is gitignored; use `.env.example`).
- Never alter starter KB entries (`kb-001`–`kb-005`) or starter CSV rows (`DB10231`–`DB10234`, `T501`–`T502`).
- Never give medical advice — always advise consulting a doctor for pregnancy, heart, medication, or child consumption safety questions.
- Never let a customer view or modify another customer's tickets or orders — enforce ownership strictly from the server Flask session.
- Never let support agents change ticket status (`open` / `resolved` is controlled only by the customer in **My Tickets**).
- Never cache truncated (`finish_reason == "length"`), order/ticket, or context-dependent follow-up replies.
- Never fake API token counts — report real provider usage metadata (clearly label offline fallbacks).
