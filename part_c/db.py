"""db.py: SQLite database layer for Daily Brew orders & support tickets.

Bonus feature: replaces O(n) CSV scans with SQLite B-tree indexes:
- idx_orders_phone  ON orders(customer_phone)
- idx_orders_awb    ON orders(awb)
- idx_tickets_phone_status ON tickets(customer_phone, status)
(order_id is PRIMARY KEY, so SQLite automatically indexes it.)
"""
import csv
import sqlite3
from datetime import datetime
from pathlib import Path

from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "daily_brew.db"
ORDERS_CSV = BASE_DIR / "orders.csv"
TICKETS_CSV = BASE_DIR / "tickets.csv"

DELAY_THRESHOLD_DAYS = 7


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(rebuild: bool = False) -> None:
    if rebuild and DB_PATH.exists():
        DB_PATH.unlink()

    conn = get_conn()
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS orders (
            order_id TEXT PRIMARY KEY,
            customer_phone TEXT NOT NULL,
            customer_name TEXT NOT NULL,
            created_at TEXT NOT NULL,
            status TEXT NOT NULL,
            courier TEXT DEFAULT '',
            awb TEXT DEFAULT '',
            pincode TEXT DEFAULT '',
            items TEXT DEFAULT '',
            total INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS tickets (
            ticket_id TEXT PRIMARY KEY,
            customer_phone TEXT NOT NULL,
            order_id TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            channel TEXT NOT NULL,
            message TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open'
        );

        CREATE TABLE IF NOT EXISTS ticket_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_id TEXT NOT NULL,
            sender TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (ticket_id) REFERENCES tickets(ticket_id)
        );

        CREATE TABLE IF NOT EXISTS users (
            username TEXT PRIMARY KEY,
            password_hash TEXT NOT NULL,
            full_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'customer',
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_orders_phone ON orders(customer_phone);
        CREATE INDEX IF NOT EXISTS idx_orders_awb ON orders(awb);
        CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
        CREATE INDEX IF NOT EXISTS idx_tickets_phone_status ON tickets(customer_phone, status);
        """
    )

    # Seed orders only if empty
    if cur.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0 and ORDERS_CSV.exists():
        with open(ORDERS_CSV, encoding="utf-8") as f:
            reader = csv.DictReader(f)
            rows = [
                (
                    r["order_id"],
                    r["customer_phone"],
                    r["customer_name"],
                    r["created_at"],
                    r["status"],
                    r["courier"],
                    r["awb"],
                    r["pincode"],
                    r["items"],
                    int(r["total"]),
                )
                for r in reader
            ]
        cur.executemany(
            """
            INSERT OR IGNORE INTO orders
            (order_id, customer_phone, customer_name, created_at, status, courier, awb, pincode, items, total)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )

    # Seed tickets only if empty
    if cur.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == 0 and TICKETS_CSV.exists():
        with open(TICKETS_CSV, encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for r in reader:
                cur.execute(
                    """
                    INSERT OR IGNORE INTO tickets
                    (ticket_id, customer_phone, order_id, created_at, channel, message, status)
                    VALUES (?, ?, '', ?, ?, ?, ?)
                    """,
                    (
                        r["ticket_id"],
                        r["customer_phone"],
                        r["created_at"],
                        r["channel"],
                        r["message"],
                        r["status"],
                    ),
                )
                cur.execute(
                    """
                    INSERT INTO ticket_messages (ticket_id, sender, body, created_at)
                    VALUES (?, 'customer', ?, ?)
                    """,
                    (r["ticket_id"], r["message"], r["created_at"]),
                )

    # Seed demo accounts (user1/user1, user2/user2, user3/user3, team1/team1)
    demo_users = [
        ("user1", "user1", "Asha R", "9876500011", "customer"),
        ("user2", "user2", "Rohit K", "9876500022", "customer"),
        ("user3", "user3", "Meera S", "9876500033", "customer"),
        ("team1", "team1", "Support Agent", "0000000000", "team"),
    ]
    now_iso = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    for uname, pwd, fname, phone, role in demo_users:
        if not cur.execute("SELECT 1 FROM users WHERE username = ?", (uname,)).fetchone():
            cur.execute(
                """
                INSERT INTO users (username, password_hash, full_name, phone, role, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (uname, generate_password_hash(pwd), fname, phone, role, now_iso),
            )

    # Ensure all 3 demo customers have at least 1 visible chatbot ticket for demoing
    extra_demo_tickets = [
        ("T520", "9876500022", "DB10232", "2026-12-12T10:15:00", "chatbot", "Hi, can I get an invoice copy for my Beans 250g order DB10232?", "open"),
        ("T521", "9876500033", "DB10234", "2026-12-12T15:30:00", "chatbot", "My cold brew DB10234 was returned—when will my refund arrive?", "open"),
    ]
    for tid, phone, oid, created, ch, msg, status in extra_demo_tickets:
        if not cur.execute("SELECT 1 FROM tickets WHERE ticket_id = ?", (tid,)).fetchone():
            cur.execute(
                """
                INSERT INTO tickets (ticket_id, customer_phone, order_id, created_at, channel, message, status)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (tid, phone, oid, created, ch, msg, status),
            )
            cur.execute(
                """
                INSERT INTO ticket_messages (ticket_id, sender, body, created_at)
                VALUES (?, 'customer', ?, ?)
                """,
                (tid, msg, created),
            )

    # Normalize legacy statuses to our clean 2-state model (open / resolved)
    cur.execute("UPDATE tickets SET status = 'open' WHERE status = 'in_progress'")
    cur.execute("UPDATE tickets SET status = 'resolved' WHERE status = 'closed'")

    # Backfill missing order_id on seeded tickets (mentioned DBxxxxx first, else latest order)
    import re as _re
    blank_tickets = cur.execute(
        "SELECT ticket_id, customer_phone, message FROM tickets WHERE order_id IS NULL OR TRIM(order_id) = ''"
    ).fetchall()
    for bt in blank_tickets:
        m = _re.search(r"\b(DB\d{4,6})\b", bt["message"] or "", _re.IGNORECASE)
        matched_oid = m.group(1).upper() if m else ""
        if not matched_oid:
            lo = cur.execute(
                "SELECT order_id FROM orders WHERE customer_phone = ? ORDER BY created_at DESC LIMIT 1",
                (bt["customer_phone"],),
            ).fetchone()
            matched_oid = lo["order_id"] if lo else ""
        if matched_oid:
            cur.execute("UPDATE tickets SET order_id = ? WHERE ticket_id = ?", (matched_oid, bt["ticket_id"]))

    conn.commit()
    conn.close()


def _is_delayed(order: dict, now: datetime | None = None) -> tuple[bool, int]:
    """Returns (is_delayed, age_days) for orders shipped > 7 days ago & still not delivered."""
    now = now or datetime.now()
    try:
        created = datetime.fromisoformat(order["created_at"])
    except Exception:
        return False, 0
    age_days = max(0, (now - created).days)
    delayed = order["status"].lower() == "shipped" and age_days > DELAY_THRESHOLD_DAYS
    return delayed, age_days


def enrich_order(row) -> dict:
    d = dict(row)
    delayed, age_days = _is_delayed(d)
    d["is_delayed"] = delayed
    d["age_days"] = age_days
    return d


def suggested_reply_for_order(order: dict | None, customer_name: str = "there") -> str:
    """Generates a polite, status-aware suggested reply editable by support."""
    if not order:
        return (
            f"Hi {customer_name}, thanks for reaching out to Daily Brew! "
            "Could you please share your order ID (starting with DB) so we can check its status right away?"
        )

    oid = order["order_id"]
    status = (order["status"] or "").lower()
    courier = order.get("courier") or "our courier partner"
    awb = order.get("awb") or "pending"
    delayed = order.get("is_delayed", False)

    if status == "in queue":
        return (
            f"Hi {customer_name}, we've received your order {oid} ({order['items']}) "
            "and it is currently in queue at our roastery to be packed shortly. "
            "Orders ship in 1–2 business days—we'll share tracking details as soon as it dispatches!"
        )
    if status == "packed":
        return (
            f"Hi {customer_name}, your order {oid} ({order['items']}) is currently packed "
            "and ready at our warehouse. Orders ship in 1–2 business days, and you'll receive "
            "your tracking AWB by SMS/email as soon as it's picked up."
        )
    if status == "shipped":
        if delayed:
            return (
                f"Hi {customer_name}, I'm really sorry for the delay on your order {oid}. "
                f"It shipped via {courier} (AWB: {awb}) over {order['age_days']} days ago and "
                "isn't marked delivered yet. I've escalated this directly with the courier team "
                "for an urgent update and will keep you posted within 24 hours."
            )
        return (
            f"Hi {customer_name}, your order {oid} is on the way via {courier} "
            f"(AWB: {awb}). Standard delivery takes 3–7 business days depending on pin code. "
            "Let us know if you need anything else!"
        )
    if status == "delivered":
        return (
            f"Hi {customer_name}, our records show order {oid} ({order['items']}) was delivered "
            f"via {courier} (AWB: {awb}). If you haven't received it, please check with "
            "neighbours or building security and reply here so we can raise a courier investigation."
        )
    if status == "returned":
        return (
            f"Hi {customer_name}, I'm sorry about the inconvenience—order {oid} was marked as "
            f"returned to origin ({courier}, AWB: {awb}). Would you prefer a free reshipment "
            "or a full refund to your original payment method?"
        )
    return (
        f"Hi {customer_name}, we're checking on your order {oid} (current status: {status}). "
        "We'll update you shortly!"
    )


def search_orders(query: str) -> dict:
    """Search by phone number, order ID, or AWB; returns all orders for matched customer(s), newest first."""
    q = (query or "").strip()
    if not q:
        return {"query": q, "orders": [], "customer_phone": None}

    conn = get_conn()
    cur = conn.cursor()

    # Exact index hits first: order_id, awb, customer_phone
    phones = set()
    for sql, param in [
        ("SELECT customer_phone FROM orders WHERE UPPER(order_id) = UPPER(?)", q),
        ("SELECT customer_phone FROM orders WHERE UPPER(awb) = UPPER(?)", q),
        ("SELECT DISTINCT customer_phone FROM orders WHERE customer_phone = ?", q),
    ]:
        for row in cur.execute(sql, (param,)).fetchall():
            phones.add(row["customer_phone"])

    # Fallback partial match for convenience (phone, order ID, AWB, or customer name)
    if not phones:
        like = f"%{q}%"
        for row in cur.execute(
            """
            SELECT DISTINCT customer_phone FROM orders
            WHERE customer_phone LIKE ?
               OR UPPER(order_id) LIKE UPPER(?)
               OR UPPER(awb) LIKE UPPER(?)
               OR LOWER(customer_name) LIKE LOWER(?)
            LIMIT 10
            """,
            (like, like, like, like),
        ).fetchall():
            phones.add(row["customer_phone"])

    orders = []
    if phones:
        placeholders = ",".join("?" for _ in phones)
        rows = cur.execute(
            f"""
            SELECT * FROM orders
            WHERE customer_phone IN ({placeholders})
            ORDER BY created_at DESC
            """,
            tuple(phones),
        ).fetchall()
        orders = [enrich_order(r) for r in rows]

    # Open ticket count per customer
    open_counts = {}
    if phones:
        placeholders = ",".join("?" for _ in phones)
        for row in cur.execute(
            f"""
            SELECT customer_phone, COUNT(*) AS cnt
            FROM tickets
            WHERE status IN ('open', 'in_progress') AND customer_phone IN ({placeholders})
            GROUP BY customer_phone
            """,
            tuple(phones),
        ).fetchall():
            open_counts[row["customer_phone"]] = row["cnt"]

    conn.close()
    return {
        "query": q,
        "orders": orders,
        "open_ticket_counts": open_counts,
        "matched_phones": sorted(phones),
    }


def list_tickets(filter_mode: str = "all", phone: str | None = None, channel: str | None = None) -> list[dict]:
    """Returns enriched tickets with latest order, suggested reply, flags, and conversation messages."""
    conn = get_conn()
    cur = conn.cursor()

    # Count open tickets per phone for multi-ticket High Priority flag
    count_sql = """
        SELECT customer_phone, COUNT(*) AS cnt
        FROM tickets
        WHERE status = 'open'
    """
    count_params = []
    if channel:
        count_sql += " AND LOWER(channel) = LOWER(?)"
        count_params.append(channel.strip())
    count_sql += " GROUP BY customer_phone"
    open_count_map = {
        row["customer_phone"]: row["cnt"]
        for row in cur.execute(count_sql, tuple(count_params)).fetchall()
    }

    sql = "SELECT * FROM tickets"
    params = []
    clauses = []
    if phone:
        clauses.append("customer_phone = ?")
        params.append(phone.strip())
    if channel:
        clauses.append("LOWER(channel) = LOWER(?)")
        params.append(channel.strip())
    if filter_mode == "open":
        clauses.append("status = 'open'")
    elif filter_mode == "resolved":
        clauses.append("status = 'resolved'")
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY created_at DESC"

    raw_tickets = cur.execute(sql, tuple(params)).fetchall()
    result = []

    for t in raw_tickets:
        td = dict(t)
        c_phone = td["customer_phone"]
        # Fetch all orders for this customer so delayed flags catch older undelivered shipments too
        cust_order_rows = cur.execute(
            "SELECT * FROM orders WHERE customer_phone = ? ORDER BY created_at DESC",
            (c_phone,),
        ).fetchall()
        cust_orders = [enrich_order(r) for r in cust_order_rows]

        # Prefer explicit order_id on ticket (or mentioned in message), else latest order
        import re as _re
        mentioned_oid = td.get("order_id") or ""
        if not mentioned_oid:
            m = _re.search(r"\b(DB\d{4,6})\b", td.get("message", ""), _re.IGNORECASE)
            if m:
                mentioned_oid = m.group(1).upper()

        latest_order = None
        if mentioned_oid:
            latest_order = next((o for o in cust_orders if o["order_id"].upper() == mentioned_oid.upper()), None)
            if not latest_order:
                row = cur.execute(
                    "SELECT * FROM orders WHERE UPPER(order_id) = UPPER(?)",
                    (mentioned_oid,),
                ).fetchone()
                latest_order = enrich_order(row) if row else None
        if not latest_order and cust_orders:
            latest_order = cust_orders[0]

        delayed_orders = [o for o in cust_orders if o["is_delayed"]]
        if latest_order and latest_order["is_delayed"] and latest_order not in delayed_orders:
            delayed_orders.insert(0, latest_order)

        customer_name = latest_order["customer_name"] if latest_order else "there"

        open_cnt = open_count_map.get(c_phone, 0)
        high_priority = open_cnt > 1 and td["status"] == "open"
        has_delayed_order = bool(delayed_orders)

        if filter_mode == "high_priority" and not high_priority:
            continue
        if filter_mode == "delayed" and not has_delayed_order:
            continue

        messages = [
            dict(m)
            for m in cur.execute(
                "SELECT sender, body, created_at FROM ticket_messages WHERE ticket_id = ? ORDER BY id ASC",
                (td["ticket_id"],),
            ).fetchall()
        ]

        td["customer_name"] = customer_name if customer_name != "there" else f"Customer {c_phone[-4:]}"
        td["latest_order"] = latest_order
        td["delayed_order"] = delayed_orders[0] if delayed_orders else None
        td["open_ticket_count"] = open_cnt
        td["high_priority"] = high_priority
        td["has_delayed_order"] = has_delayed_order
        td["suggested_reply"] = suggested_reply_for_order(latest_order, customer_name)
        td["messages"] = messages
        result.append(td)

    # Sort high-priority multi-ticket open customers prominently to the top!
    result.sort(
        key=lambda x: (
            0 if x["high_priority"] else (1 if x["has_delayed_order"] else 2),
            0 if x["status"] == "open" else 1,
            x["created_at"],
        )
    )
    conn.close()
    return result


def create_ticket(order_id: str, phone: str, issue: str, channel: str = "chatbot") -> dict:
    """Creates a new support ticket and initial customer message in SQLite."""
    conn = get_conn()
    cur = conn.cursor()

    # Generate next ticket ID like T512
    existing = cur.execute("SELECT ticket_id FROM tickets").fetchall()
    max_num = 500
    for r in existing:
        digits = "".join(ch for ch in r["ticket_id"] if ch.isdigit())
        if digits:
            max_num = max(max_num, int(digits))
    ticket_id = f"T{max_num + 1}"
    now_str = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    clean_order = (order_id or "").strip().upper()
    clean_phone = (phone or "").strip()
    clean_issue = (issue or "").strip()

    cur.execute(
        """
        INSERT INTO tickets (ticket_id, customer_phone, order_id, created_at, channel, message, status)
        VALUES (?, ?, ?, ?, ?, ?, 'open')
        """,
        (ticket_id, clean_phone, clean_order, now_str, channel, clean_issue),
    )
    cur.execute(
        """
        INSERT INTO ticket_messages (ticket_id, sender, body, created_at)
        VALUES (?, 'customer', ?, ?)
        """,
        (ticket_id, clean_issue, now_str),
    )
    conn.commit()
    conn.close()
    return {
        "ticket_id": ticket_id,
        "customer_phone": clean_phone,
        "order_id": clean_order,
        "created_at": now_str,
        "channel": channel,
        "message": clean_issue,
        "status": "open",
    }


def reply_to_ticket(ticket_id: str, reply_body: str) -> dict | None:
    """Adds a support team reply (status is controlled ONLY by the customer in My Tickets)."""
    conn = get_conn()
    cur = conn.cursor()
    exists = cur.execute("SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,)).fetchone()
    if not exists:
        conn.close()
        return None

    now_str = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    if reply_body and reply_body.strip():
        cur.execute(
            """
            INSERT INTO ticket_messages (ticket_id, sender, body, created_at)
            VALUES (?, 'support', ?, ?)
            """,
            (ticket_id, reply_body.strip(), now_str),
        )
    conn.commit()
    conn.close()
    return {"ticket_id": ticket_id, "status": exists["status"], "replied_at": now_str}


def update_ticket_status_by_customer(ticket_id: str, phone: str, new_status: str) -> dict | None:
    """Allows ONLY the ticket owner (customer) to toggle status between 'open' and 'resolved'."""
    if new_status not in ("open", "resolved"):
        return None
    conn = get_conn()
    cur = conn.cursor()
    row = cur.execute(
        "SELECT * FROM tickets WHERE ticket_id = ? AND customer_phone = ?",
        (ticket_id, phone.strip()),
    ).fetchone()
    if not row:
        conn.close()
        return None
    cur.execute(
        "UPDATE tickets SET status = ? WHERE ticket_id = ? AND customer_phone = ?",
        (new_status, ticket_id, phone.strip()),
    )
    conn.commit()
    conn.close()
    return {"ticket_id": ticket_id, "status": new_status}


def suggest_customers(query: str, limit: int = 8) -> list[dict]:
    """Returns fast autocomplete suggestions matching name, phone, order ID, or AWB."""
    q = (query or "").strip()
    if len(q) < 1:
        return []
    like = f"%{q}%"
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT customer_name, customer_phone, COUNT(*) AS order_count
        FROM orders
        WHERE LOWER(customer_name) LIKE LOWER(?)
           OR customer_phone LIKE ?
           OR UPPER(order_id) LIKE UPPER(?)
           OR UPPER(awb) LIKE UPPER(?)
        GROUP BY customer_phone, customer_name
        ORDER BY CASE WHEN LOWER(customer_name) LIKE LOWER(?) THEN 0 ELSE 1 END,
                 order_count DESC,
                 customer_name ASC
        LIMIT ?
        """,
        (like, like, like, like, f"{q}%", limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_order(order_id: str, status: str, courier: str = "", awb: str = "") -> dict | None:
    """Allows support team to update order status, courier, and AWB tracking number."""
    clean_status = (status or "").strip().lower()
    if clean_status not in ("in queue", "packed", "shipped", "delivered", "returned"):
        return None
    conn = get_conn()
    cur = conn.cursor()
    row = cur.execute("SELECT * FROM orders WHERE UPPER(order_id) = UPPER(?)", (order_id.strip(),)).fetchone()
    if not row:
        conn.close()
        return None
    cur.execute(
        "UPDATE orders SET status = ?, courier = ?, awb = ? WHERE order_id = ?",
        (clean_status, (courier or "").strip(), (awb or "").strip().upper(), row["order_id"]),
    )
    conn.commit()
    updated = cur.execute("SELECT * FROM orders WHERE order_id = ?", (row["order_id"],)).fetchone()
    conn.close()
    return enrich_order(updated)


def get_recent_orders(limit: int = 100, status: str | None = None) -> list[dict]:
    """Returns orders newest first, optionally filtered by status."""
    conn = get_conn()
    clean = (status or "").strip().lower()
    if clean in ("in queue", "packed", "shipped", "delivered", "returned"):
        rows = conn.execute(
            "SELECT * FROM orders WHERE LOWER(status) = ? ORDER BY created_at DESC LIMIT ?",
            (clean, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM orders ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    conn.close()
    return [enrich_order(r) for r in rows]


def list_delayed_orders(limit: int = 100) -> list[dict]:
    """Returns orders shipped more than DELAY_THRESHOLD_DAYS ago and still not delivered."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM orders WHERE status = 'shipped' ORDER BY created_at ASC"
    ).fetchall()
    conn.close()
    delayed = []
    for r in rows:
        eo = enrich_order(r)
        if eo["is_delayed"]:
            delayed.append(eo)
    return delayed[:limit]


def authenticate_user(username: str, password: str) -> dict | None:
    """Verifies username/password against hashed password in SQLite users table."""
    uname = (username or "").strip().lower()
    if not uname or not password:
        return None
    conn = get_conn()
    row = conn.execute("SELECT * FROM users WHERE LOWER(username) = ?", (uname,)).fetchone()
    conn.close()
    if not row or not check_password_hash(row["password_hash"], password):
        return None
    return {
        "username": row["username"],
        "full_name": row["full_name"],
        "phone": row["phone"],
        "role": row["role"],
    }


def create_user(username: str, password: str, full_name: str, phone: str) -> tuple[dict | None, str | None]:
    """Registers a new customer account in SQLite users table."""
    uname = (username or "").strip().lower()
    fname = (full_name or "").strip()
    clean_phone = (phone or "").strip()
    if len(uname) < 3 or len(password or "") < 4 or not fname or len(clean_phone) < 10:
        return None, "Please fill all fields (username ≥3 chars, password ≥4 chars, valid phone)."
    conn = get_conn()
    if conn.execute("SELECT 1 FROM users WHERE LOWER(username) = ?", (uname,)).fetchone():
        conn.close()
        return None, "Username already exists. Please choose another."
    now_iso = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    conn.execute(
        """
        INSERT INTO users (username, password_hash, full_name, phone, role, created_at)
        VALUES (?, ?, ?, ?, 'customer', ?)
        """,
        (uname, generate_password_hash(password), fname, clean_phone, now_iso),
    )
    conn.commit()
    conn.close()
    return {"username": uname, "full_name": fname, "phone": clean_phone, "role": "customer"}, None


def get_orders_for_phone(phone: str) -> list[dict]:
    """Returns all orders belonging to a specific customer phone, newest first."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM orders WHERE customer_phone = ? ORDER BY created_at DESC",
        ((phone or "").strip(),),
    ).fetchall()
    conn.close()
    return [enrich_order(r) for r in rows]


def create_order(customer_phone: str, customer_name: str, pincode: str, items_summary: str, total: int) -> dict:
    """Places a real new order directly into the SQLite orders table."""
    conn = get_conn()
    cur = conn.cursor()
    existing = cur.execute("SELECT order_id FROM orders").fetchall()
    max_num = 10234
    for r in existing:
        digits = "".join(ch for ch in r["order_id"] if ch.isdigit())
        if digits:
            max_num = max(max_num, int(digits))
    order_id = f"DB{max_num + 1}"
    now_iso = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    cur.execute(
        """
        INSERT INTO orders
        (order_id, customer_phone, customer_name, created_at, status, courier, awb, pincode, items, total)
        VALUES (?, ?, ?, ?, 'in queue', '', '', ?, ?, ?)
        """,
        (order_id, customer_phone.strip(), customer_name.strip(), now_iso, pincode.strip(), items_summary.strip(), int(total)),
    )
    conn.commit()
    conn.close()
    return {
        "order_id": order_id,
        "customer_phone": customer_phone.strip(),
        "customer_name": customer_name.strip(),
        "created_at": now_iso,
        "status": "in queue",
        "pincode": pincode.strip(),
        "items": items_summary.strip(),
        "total": int(total),
    }


def get_dashboard_stats(channel: str | None = None) -> dict:
    conn = get_conn()
    cur = conn.cursor()
    total_orders = cur.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    if channel:
        total_tickets = cur.execute(
            "SELECT COUNT(*) FROM tickets WHERE LOWER(channel) = LOWER(?)", (channel,)
        ).fetchone()[0]
        open_tickets = cur.execute(
            "SELECT COUNT(*) FROM tickets WHERE status = 'open' AND LOWER(channel) = LOWER(?)", (channel,)
        ).fetchone()[0]
        multi_ticket_customers = cur.execute(
            """
            SELECT COUNT(*) FROM (
                SELECT customer_phone FROM tickets
                WHERE status = 'open' AND LOWER(channel) = LOWER(?)
                GROUP BY customer_phone HAVING COUNT(*) > 1
            )
            """,
            (channel,),
        ).fetchone()[0]
    else:
        total_tickets = cur.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
        open_tickets = cur.execute(
            "SELECT COUNT(*) FROM tickets WHERE status = 'open'"
        ).fetchone()[0]
        multi_ticket_customers = cur.execute(
            """
            SELECT COUNT(*) FROM (
                SELECT customer_phone FROM tickets
                WHERE status = 'open'
                GROUP BY customer_phone HAVING COUNT(*) > 1
            )
            """
        ).fetchone()[0]
    shipped_rows = cur.execute("SELECT * FROM orders WHERE status = 'shipped'").fetchall()
    delayed_orders = sum(1 for r in shipped_rows if _is_delayed(dict(r))[0])
    conn.close()
    return {
        "total_orders": total_orders,
        "total_tickets": total_tickets,
        "open_tickets": open_tickets,
        "multi_ticket_customers": multi_ticket_customers,
        "delayed_orders": delayed_orders,
    }


if __name__ == "__main__":
    init_db(rebuild=True)
    stats = get_dashboard_stats()
    print(f"SQLite DB initialized at {DB_PATH} -> {stats}")
