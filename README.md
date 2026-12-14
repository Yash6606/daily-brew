# Daily Brew — Tech Intern Take-Home Assignment

A complete, integrated D2C specialty coffee platform combining **all three parts** of the assignment:
- **Part A** — Editorial, mobile-first (375 px) JSON-driven café storefront, product detail flip modal, cart & checkout, and team-managed auto-hiding offer banner.
- **Part B (Mandatory)** — **Brew Buddy** AI assistant over a curated **30-entry KB**, **Hybrid BM25 + FAISS (`fastembed` ONNX)** retrieval, **2-layer caching (exact + guarded semantic)**, **5-turn memory**, **rule-based zero-LLM bypass**, and **2-model routing** — cutting paid-equivalent cost by **90.2%** (**10.6× faster**) with **15 / 15** quality.
- **Part C** — Protected **Support Team Desk (`/support`)** backed by **SQLite + B-tree indexes** (`1,000` orders, dynamically flagged `>7d` delayed — `13` live today), split-pane chatbot ticket inbox, **Order Management** (`in queue`, `packed`, `shipped`, `delivered`, `returned` + courier & AWB editor), live autocomplete search, and editable **Suggested Replies** (no LLM).

---

## Run It in Under 5 Minutes

Everything (`kb-001`–`kb-030`, `kb.index`, `orders.csv`, `tickets.csv`, product JSONs, and images) is **already set up in the repo**, and `python app.py` automatically creates and seeds SQLite (`part_c/daily_brew.db`) with demo accounts on first launch.

```bash
# 1. Install minimal dependencies (no PyTorch — fastembed uses lightweight ONNX)
pip install -r requirements.txt

# 2. Add your free Groq API key (optional for UI demo; required for live LLM calls)
copy .env.example .env
# Edit .env and set GROQ_API_KEY=gsk_... (free at https://console.groq.com/keys)

# 3. Start the app — that's it!
python app.py
# Storefront (Part A)      : http://127.0.0.1:5000/
# Brew Buddy Full Chat     : http://127.0.0.1:5000/chat  (also popup inside /)
# Support Desk (Part C)    : http://127.0.0.1:5000/support  (requires team1 login)
```

**Optional — only run these if you want to rebuild the data/index or re-run the benchmark yourself:**

```bash
python brew_buddy/build_kb.py      # Rebuild curated 30 KB entries (kb-001..kb-030)
python brew_buddy/vector_store.py  # Rebuild pre-built FAISS index (kb.index, 45 KB)
python part_c/seed_data.py         # Regenerate 1,000 orders + tickets CSVs
python part_c/db.py                # Rebuild indexed SQLite DB + demo accounts & tickets

# Re-run Part B benchmark (requires GROQ_API_KEY)
python brew_buddy/baseline.py
python brew_buddy/optimized.py
python brew_buddy/evaluate.py
```

### Demo Accounts (1-Click Fill Inside the Sign In Modal)
| Role | Username / Password | Name | What It Unlocks |
| :--- | :--- | :--- | :--- |
| Customer | `user1` / `user1` | Asha R (`9876500011`) | Storefront, cart/orders, **only her own** tickets |
| Customer | `user2` / `user2` | Rohit K (`9876500022`) | Storefront, cart/orders, **only his own** tickets |
| Customer | `user3` / `user3` | Meera S (`9876500033`) | Storefront, cart/orders, **only her own** tickets |
| Support Team | `team1` / `team1` | Support Agent | `/support` (Chatbot Tickets, Order Management, Offer Banner) |

*(New customers can also register via **Sign Up** — passwords are hashed with `werkzeug.security` in SQLite.)*

---

## Part B (Mandatory): Brew Buddy Cost Optimization

### Verified Live Results (Baseline vs. Mine — 15 Questions on Groq Free Tier)

Both `baseline.py` and `optimized.py` were run **live against Groq** on the exact same 30-entry KB (`kb-001`–`kb-030`) and 15 evaluation questions (`brew_buddy/eval/questions.txt`).

| Version | Avg input tokens | Avg output tokens | Est. cost per 1,000 questions (₹\*) | Avg latency (s) | LLM bypassed | Good answers (out of 15) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline** (`baseline.py`, all 30 KB, `gpt-oss-120b`) | 1,751.9 | 199.8 | ₹35.34 | 7.97 s | 0 / 15 | 15 / 15 |
| **Mine** (`optimized.py`, bypass + Hybrid BM25+FAISS top-3 + routing) | **244.3** | **35.2** | **₹3.48** | **0.75 s** | **5 / 15 (33.3%)** | **15 / 15** |

- **Input tokens:** **`↓ 86.1%`** (`1,751.9` → `244.3`)
- **Output tokens:** **`↓ 82.4%`** (`199.8` → `35.2`, driven by `reasoning_effort="low"` + concise prompt + zero-LLM bypasses)
- **Estimated paid cost:** **`↓ 90.2%`** (`₹35.34` → **`₹3.48` per 1,000 questions** — **10.2× cheaper**)
- **Latency:** **`10.6× faster`** (`7.97 s` → **`0.75 s`**)

### Cost Formula Used (`USD → INR = ₹92.34`)

$$\text{Est. Cost per 1,000 Qs (₹)} = \left(\frac{\text{AvgIn} \times P_{\text{in}} + \text{AvgOut} \times P_{\text{out}}}{1{,}000{,}000}\right) \times 1{,}000 \times 92.34$$

*\*Actual spend on Groq's free tier was **₹0**. Paid reference cost for `Mine` sums each row at its routed model's published rate (`openai/gpt-oss-20b`: $0.075/$0.30 per 1M; `openai/gpt-oss-120b`: $0.15/$0.60 per 1M; rule-based bypass: $0).*

### Paid Model Cost Projection (Est. ₹ per 1,000 Qs at Measured Avg Tokens)

| Model | $/1M Input | $/1M Output | If used for Baseline (₹) | If used for Optimized tokens (₹) |
| :--- | :---: | :---: | :---: | :---: |
| `Groq GPT-OSS 20B` (small) | $0.075 | $0.30 | ₹17.67 | **₹2.67** |
| `GPT-4.1-nano` (small) | $0.100 | $0.40 | ₹23.56 | **₹3.56** |
| `Claude Haiku 5.5` (small, ≤100K) | $0.100 | $0.50 | ₹25.40 | **₹3.88** |
| `Groq GPT-OSS 120B` (big) | $0.150 | $0.60 | ₹35.34 | ₹5.33 |
| `GPT-4.1-mini` (big mid-tier) | $0.400 | $1.60 | ₹94.23 | ₹14.22 |
| `Gemini 3.8 Flash` (intro Dec 2026) | $0.750 | $3.75 | ₹190.51 | ₹29.11 |
| `Claude Sonnet 5.5` (big ceiling) | $2.000 | $10.00 | ₹508.04 | ₹77.62 |

### Per-Question Results (`brew_buddy/results_optimized.json`)

| # | Question | Baseline In/Out | Optimized Model | Opt In/Out | Route Reason | Grade |
| :---: | :--- | :---: | :--- | :---: | :--- | :---: |
| 1 | How do I make cold brew at home? | 1750 / 196 | `openai/gpt-oss-20b` | 359 / 62 | simple factual lookup | ✅ |
| 2 | How long does the cold brew last after opening? | 1751 / 216 | `openai/gpt-oss-20b` | 361 / 39 | simple factual lookup | ✅ |
| 3 | Is it okay to drink coffee during pregnancy? | 1750 / 256 | `openai/gpt-oss-120b` | 349 / 41 | medical/health-safety | ✅ |
| 4 | Heart condition & blood pressure medication? | 1759 / 206 | `openai/gpt-oss-120b` | 379 / 76 | medical/health-safety | ✅ |
| 5 | Who won the IPL? | 1746 / 94 | `rule-based (no LLM)` | 0 / 0 | off-topic (no KB match) | ✅ |
| 6 | Bottle arrived leaking & nobody replying! | 1756 / 300 | `rule-based (no LLM)` | 0 / 0 | order/complaint handover | ✅ |
| 7 | cold brew kitne din chalega? | 1749 / 271 | `openai/gpt-oss-20b` | 351 / 57 | simple factual lookup | ✅ |
| 8 | mera order kab tak aayega? | 1749 / 300 | `rule-based (no LLM)` | 0 / 0 | order/complaint handover | ✅ |
| 9 | Do you sell matcha powder? | 1748 / 119 | `openai/gpt-oss-20b` | 365 / 36 | simple factual lookup | ✅ |
| 10 | Caffeine in cold brew vs instant coffee? | 1758 / 293 | `openai/gpt-oss-120b` | 359 / 51 | multi-part query | ✅ |
| 11 | Price of Classic Cold Brew 6 pack? | 1755 / 89 | `openai/gpt-oss-20b` | 426 / 52 | simple factual lookup | ✅ |
| 12 | Can I use coupon code BREW15 on a ₹600 order? | 1755 / 206 | `openai/gpt-oss-20b` | 350 / 68 | simple factual lookup | ✅ |
| 13 | My order hasn't arrived. | 1746 / 213 | `rule-based (no LLM)` | 0 / 0 | order/complaint handover | ✅ |
| 14 | Can I get an update on my existing ticket T501? | 1753 / 112 | `rule-based (no LLM)` | 0 / 0 | existing ticket update | ✅ |
| 15 | Are black cold brew bottles vegan and sugar-free? | 1753 / 126 | `openai/gpt-oss-20b` | 366 / 46 | simple factual lookup | ✅ |

### Chatbot Features Built (Caching, Memory, Retrieval, Safety)
- **Rule-based Zero-LLM Bypass:** Order, delivery, tracking, refund, complaint queries (plus fuzzy mobile typo detection via `difflib`, e.g., `"my dilevry is not recivef"`), existing ticket updates (`T501`), and off-topic questions (`0` KB matches) all return at **`0` tokens, `0.00 s`**.
- **Two-Layer Caching:**
  - **Exact cache (`brew_buddy/cache.json`):** Normalized lowercase/punctuation-stripped keys for instant `0`-token repeats (FAQs & small talk).
  - **Guarded semantic cache (`brew_buddy/semantic_cache.json`):** Reuses `fastembed` vectors (`sim ≥ 0.84`, **7-day TTL**, **LRU cap 500**) so paraphrases (*"how to make brew"*, *"best way to make brew"*) hit cache without re-embedding old entries. Excludes follow-ups, truncated replies (`finish_reason == "length"`), medical queries, numbers/coupon codes, and mismatched product/flavour keywords.
- **5-Turn Sliding Window Memory:** Keeps the last 5 user/assistant turns (10 messages) for natural follow-ups (e.g., *"Caffeine in Classic?"* → *"And what about Hazelnut?"*), enriching retrieval with the previous turn while skipping global cache for context-dependent follow-ups.
- **Hybrid BM25 + FAISS Retrieval (RRF):** Pure-Python BM25 (+ Hinglish synonym expansion) merged with local FAISS `IndexFlatIP` (`fastembed` ONNX `BAAI/bge-small-en-v1.5`, pre-built `kb.index` = **45 KB**) via Reciprocal Rank Fusion to pick the **top 3 of 30 KB entries**. Automatically falls back to BM25 if FAISS isn't available.
- **Real SSE Streaming:** `/api/chat/stream` streams live Groq token chunks (`chunk.x_groq.usage`) with a smooth typing queue in the chat UI.

### Part B Bonus: Launching in Dubai Without Copy-Pasting
See [`brew_buddy/config/markets.json`](brew_buddy/config/markets.json). Rather than duplicating prompts or code, all region-specific values—`currency` (`INR` / `AED`), `shipping_dispatch_days`, `delivery_window_days`, `free_shipping_threshold`, `active_promo_code`, `prices`, `languages` (`en`/`hi-en` vs `en`/`ar`), and `system_prompt_addendum`—live in one config keyed by market code (`IN`, `AE`). Adding Dubai simply selects `market="AE"` at request time and swaps in the regional KB shard.

---

## Ticket & Support Workflow (Connecting Part B ↔ Part C)

```text
Customer asks in Brew Buddy (order / delivery / typo / complaint)
   │
   ▼  Rule-based bypass (0 LLM tokens — never hits LLM)
Shows "Raise a Ticket" button -> Customer enters Order ID & issue
   │
   ▼  Saved to SQLite (tickets + ticket_messages, status = 'open')
Ticket appears in /support -> "Chatbot Tickets" tab (team1 login required)
   │  • Auto-flags: High Priority (>1 Open Ticket) & Delayed (>7d Shipped)
   │  • Auto-links any DBxxxxx order ID mentioned in the message
   │  • Pre-fills editable Suggested Reply from order status (NO LLM used)
   ▼
Support agent replies -> Saved to SQLite immediately
   │
   ▼
Customer sees the live reply inside "My Tickets"
   • ONLY the logged-in customer can toggle status: open ↔ resolved
   • Strict session privacy: customers can NEVER view or edit other users' tickets
```

*(Asking `"any update on ticket T501?"` also skips the LLM and directs the user straight to **My Tickets**.)*

---

## Part A: Boutique Storefront + Offer Banner

- **All product content comes from JSON (`part_a/data/*.json`)** — 7 files covering Cold Brew, Coffee Beans, and Instant Coffee (including `classic-cold-brew.json`: ₹540, MRP ₹600, 3 benefits, ingredients, how to serve, 4 FAQs, and reviews). Clicking any card triggers a smooth **180° right-to-left flip-to-center animation** opening the shared Product Detail modal with **Add to Bag**.
- **Config-driven Offer Banner (`part_a/data/offer.config.json`):** Driven by `start_date` and `end_date` — **automatically hides outside those dates** (test via `/?date=2027-01-15`). **`team1`** can edit it live right inside the **Offer Banner** tab on `/support`.
- **Mobile-first at 375 px:** Dedicated responsive breakpoints, compact header, zero horizontal overflow, full-width bottom-docked **Brew Buddy** popup widget with `overscroll-behavior: contain`.
- **Real Cart & Checkout:** Server-side price calculation + `BREW15` discount → inserts real orders straight into SQLite (`status = 'in queue'`).

### Part A Bonus: How I'd Release Safely on a Live Store
1. **Preview first:** Deploy to a staging branch/URL and verify mobile (375 px), JSON schema validation, and offer-banner date boundaries (`?date=...`) before merging.
2. **Test safely:** Keep the offer banner and new template behind a feature flag / config toggle (`enabled: false` until launch); run automated checks verifying prices match the backend catalog.
3. **Instant rollback:** Because product content and banners live in JSON/config files (and code is Git-versioned), revert either the single config file (`offer.config.json`) or the last release tag in seconds with zero database downtime.

---

## Part C: Scaling Question — 1 Lakh (100,000) Orders

**Would naive CSV search still be fast at 1 lakh orders?**
- **No.** Scanning 100,000 CSV lines sequentially on every search is **O(n)** and incurs repeated disk I/O and parsing overhead, slowing down quickly under concurrent support agents.

**What we used (Bonus: SQLite + B-tree Indexes):**
- In [`part_c/db.py`](part_c/db.py), we store all orders and tickets in **SQLite** with B-tree indexes:
  - `orders(order_id)` *(automatic `PRIMARY KEY` index)*
  - `orders(customer_phone)` *(`idx_orders_phone`)*
  - `orders(awb)` *(`idx_orders_awb`)*
  - `orders(status)` *(`idx_orders_status`)*
  - `tickets(customer_phone, status)` *(`idx_tickets_phone_status`)*
- With B-tree indexes, exact lookups drop from **O(n)** to **O(log n)** (~17 tree comparisons for 100,000 rows, typically **<1 ms**). For multi-server production traffic with heavy concurrent writes, migrate the exact same schema and indexes to **PostgreSQL** (and add **Redis** for shared caching and hot-read speed).

---

## AI Workflow Files Included
- [`AGENTS.md`](AGENTS.md) — Project structure, commands, conventions, and guardrails.
- [`AI_NOTES.md`](AI_NOTES.md) — 3 real AI mistakes caught & fixed + 1 decision made against the AI's suggestion (`max_tokens=220` + `reasoning_effort="low"`).
- [`ai-logs/session_transcript.md`](ai-logs/session_transcript.md) — Exported full AI session transcript (API keys scrubbed).

---

## What I'd Do Next With Another Week
1. Move `cache.json` / `semantic_cache.json` to **Redis** with tag-based invalidation when a KB entry or price changes.
2. Add **SMS** for customers log-in.
3. Connect real **WhatsApp / Email outbound webhooks** when support sends a reply in `/support` or updates an order status/AWB.
4. Add **automated LLM-as-a-judge** evaluation over an expanded 50-question test set covering Hinglish, typos, and multi-turn follow-ups.

