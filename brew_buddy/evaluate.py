"""evaluate.py: Compares baseline.py vs optimized.py results and prints
summary + per-question markdown tables plus paid-model cost projections.

Usage:
    python brew_buddy/evaluate.py
"""
import json
from pathlib import Path

BASE_DIR = Path(__file__).parent
USD_TO_INR = 92.34  # Mid-Dec 2026 reference rate

# Published pricing per 1M tokens (USD)
PAID_MODELS = {
    "Groq GPT-OSS 20B (small)": (0.075, 0.30),
    "Groq GPT-OSS 120B (big)": (0.15, 0.60),
    "GPT-4.1-nano (small)": (0.10, 0.40),
    "Claude Haiku 5.5 (small, <=100K)": (0.10, 0.50),
    "GPT-4.1-mini (big mid-tier)": (0.40, 1.60),
    "Gemini 3.8 Flash (intro Dec 2026)": (0.75, 3.75),
    "Claude Sonnet 5.5 (big ceiling)": (2.00, 10.00),
}


def cost_per_1k_inr(avg_in: float, avg_out: float, price_in: float, price_out: float) -> float:
    usd_per_q = (avg_in * price_in + avg_out * price_out) / 1_000_000
    return usd_per_q * 1_000 * USD_TO_INR


def summarize(rows: list[dict], label: str) -> dict:
    n = len(rows) or 1
    avg_in = sum(r["input_tokens"] for r in rows) / n
    avg_out = sum(r["output_tokens"] for r in rows) / n
    avg_lat = sum(r["latency_s"] for r in rows) / n
    return {
        "label": label,
        "count": len(rows),
        "avg_in": round(avg_in, 1),
        "avg_out": round(avg_out, 1),
        "avg_lat": round(avg_lat, 2),
        "bypassed": sum(1 for r in rows if r["input_tokens"] == 0 and "no LLM" in r.get("model_used", "")),
    }


def main():
    base_path = BASE_DIR / "results_baseline.json"
    opt_path = BASE_DIR / "results_optimized.json"

    if not base_path.exists() or not opt_path.exists():
        print("Missing results files. Run both first:")
        print("  python brew_buddy/baseline.py")
        print("  python brew_buddy/optimized.py")
        return

    base = json.loads(base_path.read_text(encoding="utf-8"))
    opt = json.loads(opt_path.read_text(encoding="utf-8"))

    s_base = summarize(base, "Baseline (full 30-KB, big model)")
    s_opt = summarize(opt, "Optimized (bypass + Hybrid BM25+FAISS top-3 + routing)")

    # Reference paid cost using Groq paid rates
    base_inr = cost_per_1k_inr(s_base["avg_in"], s_base["avg_out"], *PAID_MODELS["Groq GPT-OSS 120B (big)"])
    # Compute optimized paid cost per-row depending on routed model
    opt_total_usd = 0.0
    for r in opt:
        m = r.get("model_used", "")
        if "no LLM" in m:
            continue
        p_in, p_out = PAID_MODELS["Groq GPT-OSS 120B (big)"] if "120b" in m else PAID_MODELS["Groq GPT-OSS 20B (small)"]
        opt_total_usd += (r["input_tokens"] * p_in + r["output_tokens"] * p_out) / 1_000_000
    opt_inr = (opt_total_usd / (len(opt) or 1)) * 1_000 * USD_TO_INR

    print("## Summary (Baseline vs Optimized)\n")
    print("| Version | Avg input tokens | Avg output tokens | Est. cost / 1,000 Qs (₹, paid ref) | Avg latency (s) | LLM bypassed |")
    print("| :--- | :---: | :---: | :---: | :---: | :---: |")
    print(f"| {s_base['label']} | {s_base['avg_in']} | {s_base['avg_out']} | ₹{base_inr:.2f} | {s_base['avg_lat']} | 0 / {s_base['count']} |")
    print(f"| {s_opt['label']} | {s_opt['avg_in']} | {s_opt['avg_out']} | ₹{opt_inr:.2f} | {s_opt['avg_lat']} | {s_opt['bypassed']} / {s_opt['count']} |")

    reduction = (1 - s_opt["avg_in"] / s_base["avg_in"]) * 100 if s_base["avg_in"] else 0
    print(f"\nInput token reduction: **{reduction:.1f}%**")

    print("\n## Paid Model Cost Comparison (Est. ₹ per 1,000 Questions at measured avg tokens)\n")
    print("| Model | $/1M In | $/1M Out | If used for Baseline (₹) | If used for Optimized tokens (₹) |")
    print("| :--- | :---: | :---: | :---: | :---: |")
    for name, (p_in, p_out) in PAID_MODELS.items():
        b_c = cost_per_1k_inr(s_base["avg_in"], s_base["avg_out"], p_in, p_out)
        o_c = cost_per_1k_inr(s_opt["avg_in"], s_opt["avg_out"], p_in, p_out)
        print(f"| {name} | ${p_in:.3f} | ${p_out:.2f} | ₹{b_c:.2f} | ₹{o_c:.2f} |")

    print("\n## Per-Question Breakdown\n")
    print("| # | Question | Baseline In/Out | Optimized Model | Opt In/Out | Reason |")
    print("| :---: | :--- | :---: | :--- | :---: | :--- |")
    for i, (b, o) in enumerate(zip(base, opt), start=1):
        q_short = b["question"][:52] + ("..." if len(b["question"]) > 52 else "")
        print(
            f"| {i} | {q_short} | {b['input_tokens']}/{b['output_tokens']} | "
            f"`{o.get('model_used','')}` | {o['input_tokens']}/{o['output_tokens']} | {o.get('route_reason','')} |"
        )


if __name__ == "__main__":
    main()
