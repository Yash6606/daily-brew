"""optimized.py: Cost-optimized Brew Buddy assistant.

Optimization layers (in order):
1. Rule-based existing-ticket update bypass (0 LLM tokens) -> directs to My Tickets.
2. Rule-based order/complaint intent bypass (0 LLM tokens) -> shows Raise a Ticket button.
3. Exact / normalized response cache (0 LLM tokens) -> avoids repeat LLM calls.
4. Pure-Python BM25 retrieval over all 200 KB entries -> sends ONLY top 3 entries.
   Includes lightweight Hinglish-to-English synonym expansion.
5. Smart model routing -> SMALL_MODEL for simple single-fact questions,
   BIG_MODEL for medical/health-safety, angry/frustrated, multi-part, or low-confidence queries.
"""
import difflib
import glob
import json
import math
import os
import re
import time
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

import sys

BASE_DIR = Path(__file__).parent
if str(BASE_DIR.parent) not in sys.path:
    sys.path.insert(0, str(BASE_DIR.parent))
load_dotenv(BASE_DIR.parent / ".env")

BIG_MODEL = os.getenv("BIG_MODEL", "openai/gpt-oss-120b")
SMALL_MODEL = os.getenv("SMALL_MODEL", "openai/gpt-oss-20b")
RETRIEVER_MODE = os.getenv("RETRIEVER", "hybrid").strip().lower()  # hybrid | faiss | bm25
CACHE_PATH = BASE_DIR / "cache.json"
SEMANTIC_CACHE_PATH = BASE_DIR / "semantic_cache.json"
SEMANTIC_SIM_THRESHOLD = 0.84
SEMANTIC_TTL_SECONDS = 7 * 24 * 3600  # 7-day TTL
SEMANTIC_MAX_ENTRIES = 500            # LRU cap (drops least-recently-used entry)

PRODUCT_KEYWORDS = {
    "classic", "hazelnut", "vanilla", "decaf", "arabica", "robusta", "beans",
    "instant", "concentrate", "gift", "sachets", "strong", "dark", "light",
    "matcha", "tea", "assorted", "combo", "pitcher", "frother", "grinder",
}

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "in", "on", "at", "of", "to",
    "for", "and", "or", "it", "this", "that", "do", "does", "did", "can", "i",
    "my", "me", "you", "your", "we", "our", "how", "what", "when", "where",
    "which", "much", "many", "with", "about", "after", "before", "from", "by",
}

# Lightweight Hinglish -> English expansion so BM25 retrieves the right KB entry
HINGLISH_MAP = {
    "kitne": "how many",
    "kitna": "how much",
    "din": "days",
    "chalega": "last opened finish shelf life refrigerated",
    "chalta": "last opened finish shelf life",
    "rakh": "store storage keep",
    "rakhna": "store storage keep",
    "kaise": "how make brew",
    "banaye": "make brew",
    "banate": "make brew",
    "banao": "make brew",
    "kab": "when",
    "tak": "long days",
    "aayega": "delivery arrive order shipping",
    "aayegi": "delivery arrive order shipping",
    "mera": "my",
    "meri": "my",
    "kahan": "where",
    "kaha": "where",
    "nahi": "not",
    "mila": "received arrived",
    "toota": "broken damaged leaking",
    "leak": "leaking damaged",
    "paisa": "refund money",
    "wapas": "refund return",
    "kimat": "price cost",
    "fridge": "refrigerated cold fridge",
    "garam": "hot warm",
    "thanda": "cold chilled iced",
    "peena": "drink",
    "pi": "drink",
    "sakte": "safe okay can",
    "pet": "stomach",
    "dawa": "medication doctor",
    "dawai": "medication doctor",
}

SMALL_TALK_SYSTEM_PROMPT = "You are Brew Buddy, a warm, human-like assistant for Daily Brew coffee. Chat naturally on greetings, how-are-you, thanks, goodbyes, or how-you-can-help in 1 short sentence (<=22 words). For how you can help: say you answer coffee questions (cold brew, beans, instant, brewing, storage, caffeine, offers) and help raise a support ticket for order issues. Don't answer trivia like sports/politics."

SMALL_TALK_HINT = re.compile(
    r"^\s*(hi+|he+y+|he+lo+|hlo|hy+|by+|bye+|gud|good\s+(mrng|morning|afternoon|evening|night)|gm|gn|namaste|hola|sup|yo|thanks?|thank\s+you|thx|ty|shukriya|dhanyawad|how\s+are\s+you|how\s+can\s+you\s+(help|assist\w*|assit\w*)|kaise\s+ho|kya\s+haal|who\s+are\s+you|what\s+(can|do)\s+you\s+do|help|ok|okay|cool|nice|great|awesome|take\s+care|see\s+you|tata|tc)\b",
    re.IGNORECASE,
)

TICKET_UPDATE_PATTERNS = [
    r"\bticket\s*(status|update|progress|reply|check|follow[- ]?up)\b",
    r"\bupdate\s+on\s+(my\s+)?ticket\b",
    r"\bexisting\s+ticket\b",
    r"\bmy\s+ticket(s)?\b",
    r"\bt\d{3,6}\b",
    r"\bticket\s*(id|no|number|#)?\s*[:#]?\s*t?\d{3,6}\b",
]

ORDER_COMPLAINT_PATTERNS = [
    r"\bwhere\s+is\s+my\s+order\b",
    r"\border(s)?\s*(list|history|status|tracking|track|update|details|info|id|number|delayed|late|missing|issue|problem|help|not\s+received|hasn'?t\s+arrived|did\s+not\s+arrive|cancel|return|replace)\b",
    r"\b(my|mera|meri|all|past|previous|recent|check|show|get|view|see)\s+(order|orders|delivery|parcel|shipment)\b",
    r"\b(delivery|shipping|shipment|courier|awb|parcel)\s*(status|track|tracking|update|time|date|delay|delayed|late|issue|problem|help|list|info)\b",
    r"\b(cancel|return|refund|replace|replacement|reship|change\s+address|address\s+change)\b",
    r"\bhasn'?t\s+arrived\b",
    r"\bnot\s+delivered\b",
    r"\bnever\s+(got|received)\s+my\b",
    r"\border\s+kab\s+tak\b",
    r"\border\s+kaha(n)?\b",
    r"\border\s+nahi\s+mila\b",
    r"\btrack\s+db\d+\b",
    r"\bdb\d{4,6}\b",
    r"\b(leaking|leaked|broken|cracked|damaged|spilled|expired\s+item|wrong\s+item|missing\s+item)\b",
    r"\b(refund\s+please|want\s+(a\s+)?refund|raise\s+(a\s+)?ticket|complaint|file\s+a\s+complaint|nobody\s+is\s+replying)\b",
    r"\bparcel\s+(not|hasn'?t|missing|damaged|late)\b",
    r"\bwhen\s+will\s+(i\s+get|my\s+.+\s+arrive|it\s+arrive|it\s+deliver)\b",
]

MEDICAL_PATTERNS = [
    r"\b(pregnan\w*|breastfeed\w*|lactat\w*|heart\w*|cardiac\w*|chest\s+pain|blood\s+pressure|\bbp\b|hypertension|medication\w*|medicine\w*|pill\w*|tablet\w*|diabet\w*|sugar\s+patient|thyroid|acid\s+reflux|gerd|ulcer\w*|doctor\w*|physician|pediatric\w*|palpitation\w*|anxiety|insomnia|migraine\w*|allerg\w*|health\s+(issue|problem|condition)\w*|dawa|dawai|dil\s+ki)\b"
]

AGE_CONSUMPTION_PATTERN = re.compile(
    r"(?=.*\b(child\w*|kids?|bab(y|ies)|toddler\w*|year[- ]?old|teen\w*)\b)(?=.*\b(safe|okay|ok|drink|drinking|consume|consumption|give|good|bad|harmful|allow\w*|should|health|caffeine|effect\w*|pi|peena)\b)",
    re.IGNORECASE,
)


def _is_medical_query(question: str) -> bool:
    q = question.lower()
    return any(re.search(p, q) for p in MEDICAL_PATTERNS) or bool(AGE_CONSUMPTION_PATTERN.search(q))

ANGRY_PATTERNS = [
    r"\b(angry|furious|worst|terrible|pathetic|scam|fraud|ridiculous|useless|nobody\s+is\s+replying|sick\s+of|fed\s+up|disappointed|unacceptable|horrible)\b",
    r"!{2,}",
]

SYSTEM_PROMPT = """You are Brew Buddy, the friendly assistant for Daily Brew coffee.
Answer ONLY using the relevant knowledge base entries below.
Keep your final reply concise: 1–2 short sentences (under 40 words) and always finish with a complete sentence.
If the answer is not in the provided knowledge base, say you are not sure and offer to connect the customer to the support team.
Never give medical advice—for pregnancy, heart conditions, or medication questions, always advise consulting a doctor.
If the customer writes in Hinglish, reply clearly in friendly English (or light Hinglish).

RELEVANT KNOWLEDGE BASE:
{kb}
"""


def _normalize(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^\w\s₹]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text


def _tokenize(text: str, expand_hinglish: bool = False) -> list[str]:
    norm = _normalize(text)
    tokens = []
    for tok in norm.split():
        if tok in STOPWORDS or len(tok) <= 1:
            continue
        tokens.append(tok)
        if expand_hinglish and tok in HINGLISH_MAP:
            tokens.extend(HINGLISH_MAP[tok].split())
    return tokens


def load_kb_entries() -> list[dict]:
    entries = []
    for path in sorted(glob.glob(str(BASE_DIR / "kb" / "kb-*.yaml"))):
        raw = Path(path).read_text(encoding="utf-8")
        entry_id = topic = text = ""
        for line in raw.splitlines():
            s = line.strip()
            if s.startswith("- id:"):
                entry_id = s.split(":", 1)[1].strip()
            elif s.startswith("topic:"):
                topic = s.split(":", 1)[1].strip()
            elif s.startswith("text:"):
                text = s.split(":", 1)[1].strip()
        if entry_id and text:
            entries.append({"id": entry_id, "topic": topic, "text": text})
    return entries


class BM25Retriever:
    """Lightweight pure-Python BM25 retriever (zero external dependencies)."""

    def __init__(self, entries: list[dict], k1: float = 1.5, b: float = 0.75):
        self.entries = entries
        self.k1 = k1
        self.b = b
        self.docs = [
            _tokenize(f"{e['topic']} {e['text']}", expand_hinglish=False)
            for e in entries
        ]
        self.doc_freqs = Counter()
        for doc in self.docs:
            for tok in set(doc):
                self.doc_freqs[tok] += 1
        self.avgdl = (
            sum(len(d) for d in self.docs) / len(self.docs) if self.docs else 1.0
        )
        self.N = len(self.docs)

    def retrieve(self, query: str, top_k: int = 3) -> tuple[list[dict], float]:
        q_tokens = _tokenize(query, expand_hinglish=True)
        if not q_tokens:
            return [], 0.0

        scores = []
        for idx, doc in enumerate(self.docs):
            tf = Counter(doc)
            dl = len(doc)
            score = 0.0
            for qt in q_tokens:
                if qt not in tf:
                    continue
                df = self.doc_freqs.get(qt, 0)
                idf = math.log((self.N - df + 0.5) / (df + 0.5) + 1.0)
                denom = tf[qt] + self.k1 * (1 - self.b + self.b * (dl / self.avgdl))
                score += idf * (tf[qt] * (self.k1 + 1)) / denom
            scores.append((score, idx))

        scores.sort(reverse=True)
        top = [(s, self.entries[i]) for s, i in scores[:top_k] if s > 0]
        top_score = top[0][0] if top else 0.0
        return [e for _, e in top], round(top_score, 3)


ORDER_FUZZY_WORDS = {
    "order", "orders", "delivery", "delivered", "deliver", "shipping", "shipped",
    "shipment", "courier", "parcel", "tracking", "refund", "cancel", "complaint",
    "damaged", "leaking", "dispatched", "received",
}


def detect_rule_intent(question: str) -> str | None:
    """Rule-based bypass detector. Returns 'ticket_update', 'order_complaint', or None."""
    q = question.lower().strip()
    # Check existing ticket update BEFORE general order/complaint
    for pat in TICKET_UPDATE_PATTERNS:
        if re.search(pat, q):
            return "ticket_update"
    # Let coupon/promo/offer questions and "how to order/buy" still use KB + LLM
    if re.search(r"\b(coupon|promo|code|discount|offer|brew15|welcome10|buy\s*2)\b", q):
        return None
    if re.search(r"\bhow\s+(to|do\s+i|can\s+i)\s+(order|buy|place\s+an\s+order|shop)\b", q):
        return None
    for pat in ORDER_COMPLAINT_PATTERNS:
        if re.search(pat, q):
            return "order_complaint"
    # Direct catch-all: anything else mentioning order/delivery/shipping/tracking -> Raise a Ticket
    if re.search(r"\b(order|orders|delivery|delivered|deliver|shipping|shipped|shipment|courier|awb|parcel|track|tracking|dispatch|dispatched|rto)\b", q):
        return "order_complaint"
    # Typo-tolerant fuzzy match (e.g. "dilevry", "odrer", "recivef", "shiping", "refnd")
    for tok in re.findall(r"[a-z]{4,}", q):
        if tok in ("powder", "price", "pack", "maker", "making", "water", "older", "colder", "other"):
            continue
        cutoff = 0.78 if len(tok) <= 5 else 0.72
        if difflib.get_close_matches(tok, ORDER_FUZZY_WORDS, n=1, cutoff=cutoff):
            return "order_complaint"
    return None


def choose_model(question: str, top_score: float, retrieved_entries: list[dict] | None = None) -> tuple[str, str]:
    """Routes simple factual queries to SMALL_MODEL and complex ones to BIG_MODEL."""
    q = question.lower()
    if _is_medical_query(question):
        return BIG_MODEL, "medical/health-safety"
    if any(re.search(p, q) for p in ANGRY_PATTERNS):
        return BIG_MODEL, "angry/frustrated tone"
    if top_score < 2.2:
        return BIG_MODEL, "low retrieval confidence"
    if len(question.split()) > 18 or " vs " in q or (" and " in q and top_score < 12.0):
        return BIG_MODEL, "multi-part query"
    return SMALL_MODEL, "simple factual lookup"


def _load_cache() -> dict:
    if CACHE_PATH.exists():
        try:
            return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def _save_cache(cache: dict) -> None:
    CACHE_PATH.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")


def _extract_product_sig(text: str) -> list[str]:
    tokens = set(_normalize(text).split())
    return sorted(tokens & PRODUCT_KEYWORDS)


def _is_semantic_cache_eligible(question: str, is_followup: bool) -> bool:
    """Skip semantic caching for follow-ups, medical queries, or queries with numbers/codes."""
    if is_followup:
        return False
    q = question.lower()
    if any(re.search(p, q) for p in MEDICAL_PATTERNS):
        return False
    if re.search(r"\d", q):  # Avoid false hits on ₹600 vs ₹400, BREW15 vs WELCOME10, 250g vs 500g
        return False
    return True


def _load_semantic_cache() -> list[dict]:
    if not SEMANTIC_CACHE_PATH.exists():
        return []
    try:
        items = json.loads(SEMANTIC_CACHE_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    now = time.time()
    # Drop expired entries (7-day TTL)
    return [it for it in items if now - it.get("created_at", 0) < SEMANTIC_TTL_SECONDS]


def _save_semantic_cache(items: list[dict]) -> None:
    # Enforce LRU cap by keeping the most recently used entries
    if len(items) > SEMANTIC_MAX_ENTRIES:
        items.sort(key=lambda x: x.get("last_used", 0), reverse=True)
        items = items[:SEMANTIC_MAX_ENTRIES]
    SEMANTIC_CACHE_PATH.write_text(
        json.dumps(items, ensure_ascii=False), encoding="utf-8"
    )


def _embed_query_vec(query: str):
    """Returns L2-normalized float32 vector reusing fastembed, or None if unavailable."""
    if not FAISS_RETRIEVER.available:
        return None
    try:
        import faiss
        import numpy as np

        embedder = FAISS_RETRIEVER._ensure_embedder()
        vec = np.array(list(embedder.embed([query])), dtype="float32")
        faiss.normalize_L2(vec)
        return vec[0]
    except Exception:
        return None


def _semantic_cache_lookup(question: str, q_vec) -> tuple[dict | None, float]:
    """Finds best semantic cache hit above threshold with matching product signature."""
    if q_vec is None:
        return None, 0.0
    items = _load_semantic_cache()
    if not items:
        return None, 0.0

    import numpy as np

    q_sig = _extract_product_sig(question)
    best_item = None
    best_sim = 0.0
    for it in items:
        if it.get("product_sig", []) != q_sig:
            continue
        vec = np.array(it["vec"], dtype="float32")
        sim = float(np.dot(q_vec, vec))
        if sim > best_sim:
            best_sim = sim
            best_item = it

    if best_item and best_sim >= SEMANTIC_SIM_THRESHOLD:
        best_item["last_used"] = time.time()
        _save_semantic_cache(items)
        return best_item, round(best_sim, 3)
    return None, round(best_sim, 3)


def _semantic_cache_store(question: str, q_vec, text: str, model: str, retrieved_ids: list[str]) -> None:
    if q_vec is None:
        return
    now = time.time()
    items = _load_semantic_cache()
    items.append({
        "question": question,
        "answer": text,
        "orig_model": model,
        "retrieved_ids": retrieved_ids,
        "product_sig": _extract_product_sig(question),
        "vec": [round(float(x), 5) for x in q_vec.tolist()],
        "created_at": now,
        "last_used": now,
    })
    _save_semantic_cache(items)


FOLLOW_UP_HINT = re.compile(
    r"^\s*(and|but|also|what\s+about|how\s+about|or|aur|what\s+if|why|which\s+one|same|that|it|its|those|these|they|them|uska|uski|usme|is\s+it|are\s+they|can\s+i\s+also|how\s+much\s+is\s+it|price\s+of\s+that|more)\b|\b(that\s+one|this\s+one|above|previous|earlier)\b",
    re.IGNORECASE,
)


def _trim_history(history: list[dict] | None, max_turns: int = 5) -> list[dict]:
    """Keeps only the last `max_turns` user/assistant pairs (max 2 * max_turns messages)."""
    if not history:
        return []
    clean = []
    for msg in history[-(max_turns * 2):]:
        role = msg.get("role")
        content = (msg.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            clean.append({"role": role, "content": content})
    return clean


def call_llm(
    system: str,
    user: str,
    model: str,
    history: list[dict] | None = None,
) -> tuple[str, int, int, str]:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key or api_key == "your_groq_api_key_here":
        raise RuntimeError(
            "GROQ_API_KEY not set. Copy .env.example to .env and add your free Groq key."
        )

    from groq import Groq

    client = Groq(api_key=api_key)
    messages = [{"role": "system", "content": system}]
    if history:
        messages.extend(_trim_history(history, max_turns=5))
    messages.append({"role": "user", "content": user})

    kwargs = dict(
        model=model,
        messages=messages,
        temperature=0.2,
        max_tokens=220,
    )
    if "gpt-oss" in model:
        # Keep hidden reasoning brief so the complete reply fits inside max_tokens=220
        kwargs["reasoning_effort"] = "low"
    resp = client.chat.completions.create(**kwargs)
    choice = resp.choices[0]
    text = (choice.message.content or "").strip()
    finish_reason = getattr(choice, "finish_reason", "stop")
    tok_in = resp.usage.prompt_tokens if resp.usage else 0
    tok_out = resp.usage.completion_tokens if resp.usage else 0
    return text, tok_in, tok_out, finish_reason


# Initialize retrievers once at module load
KB_ENTRIES = load_kb_entries()
KB_BY_ID = {e["id"]: e for e in KB_ENTRIES}
RETRIEVER = BM25Retriever(KB_ENTRIES)

from brew_buddy.vector_store import FaissRetriever

FAISS_RETRIEVER = FaissRetriever(KB_BY_ID)


def _expand_query_for_dense(query: str) -> str:
    """Appends lightweight Hinglish & phrasing hints so retrieval nails colloquial queries."""
    hints = []
    q_low = _normalize(query)
    for tok in q_low.split():
        if tok in HINGLISH_MAP:
            hints.append(HINGLISH_MAP[tok])
    if re.search(r"\b(make|making|prepare|recipe)\s+(a\s+)?brew\b", q_low) and "cold brew" not in q_low:
        hints.append("cold brew at home coarse ground coffee cold water steep strain")
    if re.search(
        r"\b(best\s*sell\w*|top\s*sell\w*|most\s*popular|popular\s+coffee|famous|suggest\w*|suggat\w*|recommend\w*|what\s+should\s+i\s+(buy|try|get|order)|which\s+(coffee|product|one)\s+should\s+i|best\s+one|first\s+time)\b",
        q_low,
    ):
        hints.append("bestsellers classic cold brew arabica whole beans instant coffee classic reviews")
    return f"{query} {' '.join(hints)}".strip() if hints else query


def retrieve_top_k(query: str, top_k: int = 3, mode: str | None = None) -> tuple[list[dict], float, str]:
    """Retrieves top_k KB entries using hybrid (BM25 + FAISS RRF), faiss, or bm25.

    Returns: (entries, confidence_score, active_retriever_label)
    """
    chosen = (mode or RETRIEVER_MODE or "hybrid").lower()
    expanded_query = _expand_query_for_dense(query)
    bm25_entries, bm25_score = RETRIEVER.retrieve(expanded_query, top_k=8)

    if chosen == "bm25":
        return bm25_entries[:top_k], bm25_score, "bm25"

    faiss_results, faiss_err = FAISS_RETRIEVER.retrieve(expanded_query, top_k=8)

    if faiss_err:
        # Clean automatic fallback so the app still runs even without FAISS/fastembed
        return bm25_entries[:top_k], bm25_score, "bm25 (faiss fallback)"

    if chosen == "faiss":
        top = [e for e, s in faiss_results[:top_k] if s >= 0.55]
        top_score = round(faiss_results[0][1] * 10, 3) if faiss_results and faiss_results[0][1] >= 0.55 else 0.0
        return top, top_score, "faiss"

    # Hybrid: Reciprocal Rank Fusion (RRF) merges BM25 + FAISS cleanly
    rrf_k = 60.0
    rrf_scores: dict[str, float] = {}
    for rank, entry in enumerate(bm25_entries, start=1):
        rrf_scores[entry["id"]] = rrf_scores.get(entry["id"], 0.0) + 1.0 / (rrf_k + rank)
    for rank, (entry, sim) in enumerate(faiss_results, start=1):
        if sim >= 0.55:
            rrf_scores[entry["id"]] = rrf_scores.get(entry["id"], 0.0) + 1.0 / (rrf_k + rank)

    ranked_ids = sorted(rrf_scores.keys(), key=lambda i: rrf_scores[i], reverse=True)
    merged = [KB_BY_ID[eid] for eid in ranked_ids[:top_k] if eid in KB_BY_ID]
    faiss_top_sim = faiss_results[0][1] if faiss_results else 0.0
    # Only count dense similarity as confident when above the noise floor (0.55)
    dense_conf = (faiss_top_sim * 10.0) if faiss_top_sim >= 0.55 else 0.0
    confidence = round(max(bm25_score, dense_conf), 3)
    return merged, confidence, "hybrid (bm25+faiss)"


def answer(
    question: str,
    use_cache: bool = True,
    allow_offline_fallback: bool = False,
    history: list[dict] | None = None,
) -> dict:
    start = time.time()
    recent_history = _trim_history(history, max_turns=5)
    is_followup = bool(recent_history) and bool(FOLLOW_UP_HINT.search(question))

    # Layer 1 & 2: Rule-based bypass (ZERO LLM tokens)
    intent = detect_rule_intent(question)
    if intent == "ticket_update":
        return {
            "question": question,
            "answer": (
                "You can check live updates, status changes, and replies from our support team "
                "directly in the **My Tickets** section above—no need to wait! "
                "Just enter your phone number there to see all your tickets."
            ),
            "model_used": "rule-based (no LLM)",
            "route_reason": "existing ticket update",
            "retrieved_ids": [],
            "action": "open_my_tickets",
            "cache_hit": False,
            "input_tokens": 0,
            "output_tokens": 0,
            "latency_s": round(time.time() - start, 4),
        }

    if intent == "order_complaint":
        return {
            "question": question,
            "answer": (
                "I'm really sorry for the trouble with your order! I've skipped the bot queue "
                "so our support team can resolve this quickly. Click **Raise a Ticket** below "
                "to share your order ID, phone number, and issue description—we'll give you a "
                "Ticket ID right away and reply in your **My Tickets** section."
            ),
            "model_used": "rule-based (no LLM)",
            "route_reason": "order/complaint handover",
            "retrieved_ids": [],
            "action": "raise_ticket",
            "cache_hit": False,
            "input_tokens": 0,
            "output_tokens": 0,
            "latency_s": round(time.time() - start, 4),
        }

    # Layer 3: Response cache (ZERO LLM tokens) — skip cache on context-dependent follow-ups
    cache_key = _normalize(question)
    can_use_cache = use_cache and not is_followup
    cache = _load_cache() if can_use_cache else {}
    if can_use_cache and cache_key in cache:
        cached = cache[cache_key]
        return {
            "question": question,
            "answer": cached["answer"],
            "model_used": "cache (no LLM)",
            "route_reason": f"cache hit (orig: {cached.get('orig_model', '')})",
            "retrieved_ids": cached.get("retrieved_ids", []),
            "action": None,
            "cache_hit": True,
            "input_tokens": 0,
            "output_tokens": 0,
            "latency_s": round(time.time() - start, 4),
        }

    # Layer 3b: Short conversational greetings / small talk -> SMALL_MODEL (no KB needed, cached after 1st call!)
    if len(question.split()) <= 7 and SMALL_TALK_HINT.search(question):
        try:
            text, tok_in, tok_out, finish_reason = call_llm(
                SMALL_TALK_SYSTEM_PROMPT, question, model=SMALL_MODEL, history=recent_history
            )
            if can_use_cache and finish_reason != "length":
                cache[cache_key] = {
                    "answer": text,
                    "orig_model": SMALL_MODEL,
                    "retrieved_ids": [],
                }
                _save_cache(cache)
            return {
                "question": question,
                "answer": text,
                "model_used": SMALL_MODEL,
                "route_reason": "small talk (no KB)",
                "retriever": "none",
                "retrieved_ids": [],
                "action": None,
                "cache_hit": False,
                "input_tokens": tok_in,
                "output_tokens": tok_out,
                "latency_s": round(time.time() - start, 2),
            }
        except RuntimeError:
            if not allow_offline_fallback:
                raise
            return {
                "question": question,
                "answer": "Hey! I'm Brew Buddy from Daily Brew—ask me about our coffees, brewing, offers, or orders!",
                "model_used": "offline-fallback (no GROQ_API_KEY)",
                "route_reason": "small talk (offline)",
                "retriever": "none",
                "retrieved_ids": [],
                "action": None,
                "cache_hit": False,
                "input_tokens": 0,
                "output_tokens": 0,
                "latency_s": round(time.time() - start, 4),
            }

    # Layer 3c: Guarded semantic cache (raw normalized query vector, 7-day TTL + LRU cap 500)
    sem_eligible = use_cache and _is_semantic_cache_eligible(question, is_followup)
    q_vec = _embed_query_vec(_normalize(question)) if sem_eligible else None
    if sem_eligible and q_vec is not None:
        sem_hit, sem_sim = _semantic_cache_lookup(question, q_vec)
        if sem_hit:
            return {
                "question": question,
                "answer": sem_hit["answer"],
                "model_used": "semantic-cache (no LLM)",
                "route_reason": f"semantic hit sim={sem_sim} (matched: {sem_hit['question'][:32]})",
                "retriever": "semantic-cache",
                "retrieved_ids": sem_hit.get("retrieved_ids", []),
                "action": None,
                "cache_hit": True,
                "input_tokens": 0,
                "output_tokens": 0,
                "latency_s": round(time.time() - start, 4),
            }

    # Layer 4: Hybrid BM25 + FAISS retrieval (top 3 of 30 entries)
    # For follow-ups, enrich retrieval query with the previous user message
    retrieval_query = question
    if is_followup:
        last_user = next((m["content"] for m in reversed(recent_history) if m["role"] == "user"), "")
        if last_user:
            retrieval_query = f"{last_user} {question}"
    top_entries, top_score, active_retriever = retrieve_top_k(retrieval_query, top_k=3)
    # Always include kb-003 (health-safety) when a medical/consumption-safety query matches
    if _is_medical_query(question) and "kb-003" in KB_BY_ID:
        if all(e["id"] != "kb-003" for e in top_entries):
            top_entries = [KB_BY_ID["kb-003"]] + top_entries[:2]
    kb_snippet = "\n".join(
        f"- id: {e['id']}\n  topic: {e['topic']}\n  text: {e['text']}"
        for e in top_entries
    )
    if not kb_snippet:
        kb_snippet = "(No closely matching knowledge base entries found.)"

    # Layer 4b: Clear off-topic guard (0 KB matches, not medical, not follow-up) -> 0 LLM tokens!
    if not top_entries and not is_followup and not _is_medical_query(question):
        return {
            "question": question,
            "answer": (
                "I don't know about that—I can only help you with **Daily Brew coffee**, "
                "brewing tips, storage, caffeine, offers, or orders!"
            ),
            "model_used": "rule-based (no LLM)",
            "route_reason": "off-topic (no KB match)",
            "retriever": active_retriever,
            "retrieved_ids": [],
            "action": None,
            "cache_hit": False,
            "input_tokens": 0,
            "output_tokens": 0,
            "latency_s": round(time.time() - start, 4),
        }

    # Layer 5: Model routing (small vs big)
    model, route_reason = choose_model(question, top_score, retrieved_entries=top_entries)
    system = SYSTEM_PROMPT.format(kb=kb_snippet)

    try:
        text, tok_in, tok_out, finish_reason = call_llm(
            system, question, model=model, history=recent_history
        )
    except RuntimeError:
        if not allow_offline_fallback:
            raise
        # Clearly labeled offline fallback so the Flask UI can still be demoed without a key
        if any(re.search(p, question.lower()) for p in MEDICAL_PATTERNS):
            text = (
                "Daily Brew products are food, not medicine. For pregnancy, heart conditions, "
                "or medication questions, please consult your doctor."
            )
        elif top_entries and top_score >= 2.0:
            text = top_entries[0]["text"]
        else:
            text = (
                "I'm not sure about that from our knowledge base. Would you like to raise a "
                "support ticket so our team can help?"
            )
        return {
            "question": question,
            "answer": text,
            "model_used": "offline-retrieval-fallback (no GROQ_API_KEY)",
            "route_reason": f"{route_reason} (intended: {model})",
            "retriever": active_retriever,
            "retrieved_ids": [e["id"] for e in top_entries],
            "action": None,
            "cache_hit": False,
            "input_tokens": 0,
            "output_tokens": 0,
            "latency_s": round(time.time() - start, 4),
        }

    # Never cache truncated responses (finish_reason == "length") or context-dependent follow-ups
    if can_use_cache and finish_reason != "length":
        cache[cache_key] = {
            "answer": text,
            "orig_model": model,
            "retrieved_ids": [e["id"] for e in top_entries],
        }
        _save_cache(cache)
        if sem_eligible and q_vec is not None:
            _semantic_cache_store(
                question, q_vec, text, model, [e["id"] for e in top_entries]
            )

    # Safety net: if the LLM offers to connect/forward to support, show the Raise a Ticket button!
    auto_action = None
    if re.search(r"(connect|forward|hand\s+over).{0,25}support\s+team", text.lower()):
        auto_action = "raise_ticket"

    return {
        "question": question,
        "answer": text,
        "model_used": model,
        "route_reason": route_reason,
        "retriever": active_retriever,
        "retrieved_ids": [e["id"] for e in top_entries],
        "action": auto_action,
        "cache_hit": False,
        "input_tokens": tok_in,
        "output_tokens": tok_out,
        "latency_s": round(time.time() - start, 2),
    }


def answer_stream(
    question: str,
    use_cache: bool = True,
    allow_offline_fallback: bool = False,
    history: list[dict] | None = None,
):
    """Yields streaming events: {'type':'token','text':...} then {'type':'done',...meta...}.

    Streams real tokens from Groq for LLM calls, and instantly emits bypassed/cached replies.
    """
    start = time.time()
    recent_history = _trim_history(history, max_turns=5)
    is_followup = bool(recent_history) and bool(FOLLOW_UP_HINT.search(question))

    # Reuse non-LLM paths (bypass, exact cache, small-talk cache, semantic cache, off-topic)
    def _emit_full(res: dict):
        yield {"type": "token", "text": res["answer"]}
        yield {"type": "done", **res}

    intent = detect_rule_intent(question)
    if intent in ("ticket_update", "order_complaint"):
        yield from _emit_full(answer(question, use_cache=use_cache, allow_offline_fallback=allow_offline_fallback, history=history))
        return

    cache_key = _normalize(question)
    can_use_cache = use_cache and not is_followup
    cache = _load_cache() if can_use_cache else {}
    if can_use_cache and cache_key in cache:
        yield from _emit_full(answer(question, use_cache=use_cache, allow_offline_fallback=allow_offline_fallback, history=history))
        return

    is_small_talk = len(question.split()) <= 7 and bool(SMALL_TALK_HINT.search(question))
    if is_small_talk:
        system = SMALL_TALK_SYSTEM_PROMPT
        model = SMALL_MODEL
        route_reason = "small talk (no KB)"
        active_retriever = "none"
        top_entries = []
        sem_eligible = False
        q_vec = None
    else:
        sem_eligible = use_cache and _is_semantic_cache_eligible(question, is_followup)
        q_vec = _embed_query_vec(_normalize(question)) if sem_eligible else None
        if sem_eligible and q_vec is not None:
            sem_hit, sem_sim = _semantic_cache_lookup(question, q_vec)
            if sem_hit:
                yield from _emit_full({
                    "question": question,
                    "answer": sem_hit["answer"],
                    "model_used": "semantic-cache (no LLM)",
                    "route_reason": f"semantic hit sim={sem_sim} (matched: {sem_hit['question'][:32]})",
                    "retriever": "semantic-cache",
                    "retrieved_ids": sem_hit.get("retrieved_ids", []),
                    "action": None,
                    "cache_hit": True,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "latency_s": round(time.time() - start, 4),
                })
                return

        retrieval_query = question
        if is_followup:
            last_user = next((m["content"] for m in reversed(recent_history) if m["role"] == "user"), "")
            if last_user:
                retrieval_query = f"{last_user} {question}"
        top_entries, top_score, active_retriever = retrieve_top_k(retrieval_query, top_k=3)

        if not top_entries and not is_followup and not _is_medical_query(question):
            yield from _emit_full({
                "question": question,
                "answer": (
                    "I don't know about that—I can only help you with **Daily Brew coffee**, "
                    "brewing tips, storage, caffeine, offers, or orders!"
                ),
                "model_used": "rule-based (no LLM)",
                "route_reason": "off-topic (no KB match)",
                "retriever": active_retriever,
                "retrieved_ids": [],
                "action": None,
                "cache_hit": False,
                "input_tokens": 0,
                "output_tokens": 0,
                "latency_s": round(time.time() - start, 4),
            })
            return

        if _is_medical_query(question) and "kb-003" in KB_BY_ID:
            if all(e["id"] != "kb-003" for e in top_entries):
                top_entries = [KB_BY_ID["kb-003"]] + top_entries[:2]

        kb_snippet = "\n".join(
            f"- id: {e['id']}\n  topic: {e['topic']}\n  text: {e['text']}"
            for e in top_entries
        ) or "(No closely matching knowledge base entries found.)"
        model, route_reason = choose_model(question, top_score, retrieved_entries=top_entries)
        system = SYSTEM_PROMPT.format(kb=kb_snippet)

    # Stream real tokens from Groq
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key or api_key == "your_groq_api_key_here":
        if not allow_offline_fallback:
            raise RuntimeError("GROQ_API_KEY not set.")
        yield from _emit_full(answer(question, use_cache=use_cache, allow_offline_fallback=True, history=history))
        return

    from groq import Groq

    client = Groq(api_key=api_key)
    messages = [{"role": "system", "content": system}]
    if recent_history:
        messages.extend(recent_history)
    messages.append({"role": "user", "content": question})

    kwargs = dict(
        model=model,
        messages=messages,
        temperature=0.2,
        max_tokens=220,
        stream=True,
    )
    if "gpt-oss" in model:
        kwargs["reasoning_effort"] = "low"

    full_parts = []
    finish_reason = "stop"
    tok_in = tok_out = 0

    stream = client.chat.completions.create(**kwargs)
    for chunk in stream:
        xg = getattr(chunk, "x_groq", None)
        usage = getattr(chunk, "usage", None) or (getattr(xg, "usage", None) if xg else None)
        if usage:
            tok_in = getattr(usage, "prompt_tokens", None) or tok_in
            tok_out = getattr(usage, "completion_tokens", None) or tok_out
        if chunk.choices:
            ch = chunk.choices[0]
            if ch.finish_reason:
                finish_reason = ch.finish_reason
            delta = ch.delta.content if ch.delta else None
            if delta:
                full_parts.append(delta)
                yield {"type": "token", "text": delta}

    text = "".join(full_parts).strip()
    retrieved_ids = [e["id"] for e in top_entries]

    if can_use_cache and text and finish_reason != "length":
        cache[cache_key] = {
            "answer": text,
            "orig_model": model,
            "retrieved_ids": retrieved_ids,
        }
        _save_cache(cache)
        if sem_eligible and q_vec is not None:
            _semantic_cache_store(question, q_vec, text, model, retrieved_ids)

    auto_action = None
    if not is_small_talk and re.search(r"(connect|forward|hand\s+over).{0,25}support\s+team", text.lower()):
        auto_action = "raise_ticket"

    yield {
        "type": "done",
        "question": question,
        "answer": text,
        "model_used": model,
        "route_reason": route_reason,
        "retriever": active_retriever,
        "retrieved_ids": retrieved_ids,
        "action": auto_action,
        "cache_hit": False,
        "input_tokens": tok_in,
        "output_tokens": tok_out,
        "latency_s": round(time.time() - start, 2),
    }


if __name__ == "__main__":
    eval_path = BASE_DIR / "eval" / "questions.txt"
    questions = [
        q.strip() for q in open(eval_path, encoding="utf-8") if q.strip()
    ]
    # Run fresh (no cache) for fair measurement against baseline
    results = [answer(q, use_cache=False) for q in questions]
    out_path = BASE_DIR / "results_optimized.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print("done:", len(results), "questions ->", out_path)
