"""seed_data.py: Preserves the exact starter rows from the assignment PDF and
grows orders.csv to 1,000 realistic rows and tickets.csv to multi-channel sample tickets.

Deterministic random seed ensures reproducible datasets.
"""
import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).parent
ORDERS_CSV = BASE_DIR / "orders.csv"
TICKETS_CSV = BASE_DIR / "tickets.csv"

# Reference "now" anchored near the assignment sample dates (2026-11-26)
# Wait: db.py checks delayed orders against max/reference date OR actual datetime.
# Using current real dates for generated delayed orders ensures flags work live today too!
TODAY = datetime(2026, 12, 13, 12, 0, 0)

STARTER_ORDERS = [
    ["DB10231", "9876500011", "Asha R", "2026-11-20T10:12:00", "shipped", "Delhivery", "DL883201", "560034", "Cold Brew 6-pack x1", "540"],
    ["DB10232", "9876500022", "Rohit K", "2026-11-21T14:40:00", "delivered", "BlueDart", "BD772110", "400050", "Beans 250g x2", "798"],
    ["DB10233", "9876500011", "Asha R", "2026-11-25T09:05:00", "packed", "", "", "560034", "Instant Coffee x3", "747"],
    ["DB10234", "9876500033", "Meera S", "2026-11-18T18:22:00", "returned", "Delhivery", "DL883355", "110017", "Cold Brew 6-pack x1", "540"],
]

STARTER_TICKETS = [
    ["T501", "9876500011", "2026-11-26T11:00:00", "whatsapp", "where is my order??", "open"],
    ["T502", "9876500033", "2026-11-26T12:30:00", "email", "I never got my coffee, refund please", "open"],
]

FIRST_NAMES = [
    "Aarav", "Priya", "Vikram", "Neha", "Karthik", "Ananya", "Rohan", "Divya",
    "Siddharth", "Sneha", "Arjun", "Kavya", "Manish", "Pooja", "Nikhil", "Riya",
    "Suresh", "Ishita", "Rahul", "Tanvi", "Varun", "Aditi", "Deepak", "Shreya",
]
LAST_INITIALS = list("RKMSPNBTGDVLA")
PINCODES = [
    "560034", "560001", "400050", "400001", "110017", "110001", "500081",
    "600040", "411014", "700019", "380009", "302001", "201301", "122002",
]
COURIERS = [("Delhivery", "DL"), ("BlueDart", "BD"), ("DTDC", "DT"), ("XpressBees", "XB")]
PRODUCTS = [
    ("Classic Cold Brew", 540),
    ("Hazelnut Cold Brew", 570),
    ("Vanilla Cold Brew", 570),
    ("Arabica Whole Beans", 399),
    ("Dark Roast Beans", 419),
    ("Instant Coffee Classic", 249),
    ("Decaf Instant", 349),
]


def seed():
    rng = random.Random(42)

    # Create a pool of ~420 customers (so many are realistic repeat buyers)
    customers = [
        ("9876500011", "Asha R", "560034"),
        ("9876500022", "Rohit K", "400050"),
        ("9876500033", "Meera S", "110017"),
    ]
    for i in range(417):
        phone = f"98765{i + 1000:05d}"
        name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_INITIALS)}"
        pin = rng.choice(PINCODES)
        customers.append((phone, name, pin))

    orders = list(STARTER_ORDERS)
    next_id = 10235
    total_target = 1000
    # Starter row DB10231 (2026-11-20, shipped) is 1 delayed order; add exactly 9 more -> 10 total!
    delayed_added = 0
    max_extra_delayed = 9

    for _ in range(total_target - len(STARTER_ORDERS)):
        phone, name, pin = rng.choice(customers)
        days_ago = rng.randint(0, 60)
        created = TODAY - timedelta(
            days=days_ago, hours=rng.randint(0, 23), minutes=rng.randint(0, 59)
        )
        # Weighted status distribution with EXACT delayed count cap
        roll = rng.random()
        if days_ago <= 2:
            status = rng.choices(["packed", "shipped"], weights=[0.7, 0.3])[0]
        elif days_ago <= 6:
            status = rng.choices(["shipped", "delivered", "packed"], weights=[0.5, 0.4, 0.1])[0]
        elif days_ago == 7:
            # Keep boundary day-7 orders non-delayed (strictly >7 days triggers flag)
            status = rng.choices(["delivered", "packed"], weights=[0.8, 0.2])[0]
        else:
            if delayed_added < max_extra_delayed and roll < 0.08:
                status = "shipped"
                delayed_added += 1
            elif roll < 0.11:
                status = "returned"
            else:
                status = "delivered"

        if status == "packed":
            courier = ""
            awb = ""
        else:
            courier, prefix = rng.choice(COURIERS)
            awb = f"{prefix}{rng.randint(100000, 999999)}"

        item_name, price = rng.choice(PRODUCTS)
        qty = rng.choices([1, 2, 3], weights=[0.68, 0.24, 0.08])[0]
        items_str = f"{item_name} x{qty}"
        total = price * qty

        orders.append([
            f"DB{next_id}",
            phone,
            name,
            created.strftime("%Y-%m-%dT%H:%M:%S"),
            status,
            courier,
            awb,
            pin,
            items_str,
            str(total),
        ])
        next_id += 1

    with open(ORDERS_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "order_id", "customer_phone", "customer_name", "created_at",
            "status", "courier", "awb", "pincode", "items", "total",
        ])
        writer.writerows(orders)

    # Extra realistic multi-channel tickets (including repeat open tickets for Asha R & Meera S)
    extra_tickets = [
        ["T503", "9876500011", "2026-12-10T14:20:00", "chatbot", "Still waiting for my cold brew DB10231! Please check urgently.", "open"],
        ["T504", "9876500033", "2026-12-11T09:45:00", "phone", "Called earlier regarding returned order DB10234 refund status.", "open"],
        ["T505", "9876501001", "2026-12-12T10:05:00", "website", "Can I change my delivery address before dispatch?", "open"],
        ["T506", "9876501005", "2026-12-09T16:30:00", "whatsapp", "One bottle in my 6-pack arrived leaking.", "in_progress"],
        ["T507", "9876501010", "2026-12-08T11:15:00", "email", "Need GST invoice for my office order.", "resolved"],
        ["T508", "9876501012", "2026-12-12T18:10:00", "chatbot", "Order delayed more than a week, please escalate.", "open"],
        ["T509", "9876501012", "2026-12-13T09:10:00", "whatsapp", "Following up again—no tracking update since last week!", "open"],
        ["T510", "9876501020", "2026-12-11T15:00:00", "website", "Received wrong grind size for Arabica beans.", "open"],
        ["T511", "9876500022", "2026-11-28T13:00:00", "email", "Loved the beans, thank you!", "closed"],
    ]

    with open(TICKETS_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["ticket_id", "customer_phone", "created_at", "channel", "message", "status"])
        writer.writerows(STARTER_TICKETS + extra_tickets)

    print(f"Seeded {len(orders)} orders -> {ORDERS_CSV}")
    print(f"Seeded {len(STARTER_TICKETS) + len(extra_tickets)} tickets -> {TICKETS_CSV}")


if __name__ == "__main__":
    seed()
