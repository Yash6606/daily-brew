"""Generates the curated 30-entry Daily Brew knowledge base in brew_buddy/kb/.

- kb-001 through kb-005 are preserved verbatim from the assignment PDF.
- kb-006 through kb-030 are the 25 highest-value entries covering brewing,
  storage, caffeine, products (cold brew, coffee beans, instant coffee),
  offers, and orders.
- Running this script deletes any older kb-*.yaml files so exactly 30 remain.
"""
from pathlib import Path

KB_DIR = Path(__file__).parent / "kb"

# Exact starter entries from the assignment PDF (DO NOT ALTER)
STARTER_ENTRIES = [
    (
        "kb-001",
        "storage",
        "Keep Daily Brew cold brew refrigerated at 2–6°C. Once opened, finish within 7 days. "
        "Store coffee beans in an airtight container away from sunlight; use within 4 weeks of opening.",
    ),
    (
        "kb-002",
        "brewing",
        "For cold brew at home, mix 1 part coarse-ground coffee with 8 parts cold water, "
        "steep in the fridge for 12–16 hours, then strain.",
    ),
    (
        "kb-003",
        "health-safety",
        "Daily Brew products are food, not medicine. For pregnancy, heart conditions, or "
        "medication questions, advise the customer to consult their doctor. Never give medical advice.",
    ),
    (
        "kb-004",
        "orders",
        "Orders ship in 1–2 business days. Delivery takes 3–7 business days depending on pin code. "
        "For order status, ask for the order number and hand over to the support team.",
    ),
    (
        "kb-005",
        "caffeine",
        "One 200 ml bottle of Daily Brew cold brew has about 150 mg caffeine. "
        "One cup of our instant coffee has about 60 mg.",
    ),
]

# Best 25 additional entries (total = 30 exact KB entries)
EXTRA_ENTRIES = [
    # --- BREWING (5) ---
    ("brewing", "For Daily Brew instant coffee, stir 1.5 tsp (about 2 g) into 150 ml hot water at 85–90°C (never boiling 100°C water)."),
    ("brewing", "For iced instant coffee, dissolve 2 tsp instant coffee in 30 ml warm water first, then add chilled milk and ice."),
    ("brewing", "Daily Brew cold brew bottles (Classic, Hazelnut, Vanilla) are ready to drink—serve chilled at 2–6°C or pour over ice with milk or oat milk."),
    ("brewing", "French press ratio for Daily Brew beans: 15 g coarse-ground coffee per 250 ml water, steep 4 minutes, press slowly."),
    ("brewing", "Pour-over (V60) ratio: 16 g medium-fine coffee with 250 ml water at 92°C; bloom with 40 ml for 30 seconds first."),

    # --- STORAGE (3) ---
    ("storage", "Do not freeze glass cold brew bottles. Shake gently before pouring and never leave an opened bottle outside the fridge for over 2 hours."),
    ("storage", "Store instant coffee jars tightly closed in a cool, dry cupboard and always use a dry spoon to prevent clumping."),
    ("storage", "Unopened coffee bean bags stay fresh up to 6 months from the roast date. Pre-ground coffee tastes best within 2 weeks of opening; do not refrigerate beans."),

    # --- CAFFEINE (3) ---
    ("caffeine", "One 200 ml bottle of Hazelnut or Vanilla Cold Brew has about 145 mg caffeine. A brewed cup from Arabica Whole Beans has 95–120 mg caffeine, and Dark Roast Beans has 110–125 mg caffeine."),
    ("caffeine", "One cup of Daily Brew Instant Coffee Classic has about 60 mg caffeine, while Daily Brew Decaf Instant contains less than 3 mg caffeine per cup (97% caffeine-free)."),
    ("caffeine", "Daily Brew uses 100% Arabica beans in Classic Cold Brew and Classic Beans for smooth, low-acid flavour. Healthy adults generally stay under 400 mg caffeine/day; tolerance varies."),

    # --- PRODUCTS: Exact 7 Shop Products (Cold Brew, Coffee Beans, Instant Coffee) (6) ---
    ("products", "Daily Brew sells 7 products across three coffee lines online: Cold Brew (Classic, Hazelnut, Vanilla), Coffee Beans (Arabica Whole Beans, Dark Roast Beans), and Instant Coffee (Instant Coffee Classic, Decaf Instant). Our top bestsellers in each category are: Classic Cold Brew (₹540, 4.8★, 312 reviews), Arabica Whole Beans (₹399, 4.9★, 267 reviews), and Instant Coffee Classic (₹249, 4.8★, 421 reviews)."),
    ("products", "Cold Brew range (200 ml x 6 packs, ready to drink): Classic Cold Brew is ₹540 (MRP ₹600, ~150 mg caffeine), Hazelnut Cold Brew is ₹570 (MRP ₹630, ~145 mg caffeine), and Vanilla Cold Brew is ₹570 (MRP ₹630, ~145 mg caffeine)."),
    ("products", "Coffee Beans range (250 g bags): Arabica Whole Beans Medium Roast is ₹399 (MRP ₹449, ~95–120 mg caffeine/cup) and Dark Roast Beans is ₹419 (MRP ₹469, ~110–125 mg caffeine/cup). Grinds available: Whole Bean, Coarse, Medium, and Fine."),
    ("products", "Instant Coffee range (100 g glass jars): Instant Coffee Classic is ₹249 (MRP ₹299, ~50 cups, ~60 mg caffeine/cup) and Decaf Instant is ₹349 (MRP ₹399, 97% caffeine-free, <3 mg caffeine/cup)."),
    ("products", "All Daily Brew black cold brew bottles, roasted beans, and instant coffees are 100% vegan, dairy-free, gluten-free, and sugar-free with zero artificial preservatives. Hazelnut Cold Brew uses natural hazelnut flavouring (nut allergen note)."),
    ("products", "Daily Brew sells coffee only—we do not sell loose tea, green tea, or matcha powder, and we do not operate physical cafés (online D2C only)."),

    # --- OFFERS (3) ---
    ("offers", "Use coupon code BREW15 at checkout for flat 15% off on orders above ₹499 (one-time per customer, non-stackable)."),
    ("offers", "First-time buyers can use WELCOME10 for 10% off with no minimum order. Buy 2 Get 1 Free applies to eligible 6-pack cold brew bundles during active banner dates."),
    ("offers", "Free standard shipping applies on prepaid orders above ₹499. Only one coupon code can be used per order; coupons cannot be stacked."),

    # --- ORDERS & RETURNS (5) ---
    ("orders", "We ship via Delhivery, BlueDart, DTDC, and XpressBees. Metro cities receive orders in 2–4 business days; Tier-2/3 pin codes take 5–7 business days with SMS/email AWB tracking."),
    ("orders", "UPI, cards, and net banking have zero extra fee. Cash on Delivery (COD) is available on orders between ₹299 and ₹3,000 with a ₹40 fee."),
    ("orders", "For any order, delivery, tracking, order list, cancellation, or address-change request, use the Raise a Ticket button below with your order ID, phone number, and issue description. Track live status and support replies in the My Tickets section."),
    ("orders", "If an order stays 'shipped' for more than 7 days without delivery, our support team flags it as delayed and escalates with the courier."),
    ("orders", "For damaged, leaking, wrong, or missing items, raise a ticket within 48 hours with clear photos for a free replacement or refund. Prepaid refunds take 5–7 business days."),
]


def build_kb() -> int:
    KB_DIR.mkdir(parents=True, exist_ok=True)
    for old in KB_DIR.glob("kb-*.yaml"):
        old.unlink()

    all_entries = list(STARTER_ENTRIES)
    for idx, (topic, text) in enumerate(EXTRA_ENTRIES, start=len(STARTER_ENTRIES) + 1):
        all_entries.append((f"kb-{idx:03d}", topic, text))

    for entry_id, topic, text in all_entries:
        content = f"- id: {entry_id}\n  topic: {topic}\n  text: {text}\n"
        (KB_DIR / f"{entry_id}.yaml").write_text(content, encoding="utf-8")

    print(f"Generated {len(all_entries)} KB entries in {KB_DIR}")
    return len(all_entries)


if __name__ == "__main__":
    build_kb()
