"""app.py: Daily Brew integrated café storefront, Brew Buddy chatbot, and Support Desk.

Routes:
- `/`        -> Premium Café E-Commerce Storefront (Part A JSON template + offer banner + Auth + Cart)
- `/chat`    -> Brew Buddy Chatbot + My Tickets (logged-in user sees ONLY their own tickets)
- `/support` -> Support Team Dashboard (Part C: team login required)
"""
import json
import os
import sys
from datetime import date
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, redirect, render_template, request, session, stream_with_context, url_for

ROOT_DIR = Path(__file__).parent
DATA_DIR = ROOT_DIR / "part_a" / "data"
sys.path.insert(0, str(ROOT_DIR))
load_dotenv(ROOT_DIR / ".env")

from brew_buddy import optimized as brew_buddy
from part_c import db

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "daily-brew-dev-secret-2026")

# Ensure SQLite schema, 1,000 orders, demo users & tickets exist on startup
db.init_db(rebuild=False)


def _load_all_products() -> list[dict]:
    products = []
    for path in sorted(DATA_DIR.glob("*.json")):
        if path.name == "offer.config.json":
            continue
        products.append(json.loads(path.read_text(encoding="utf-8")))
    return products


def _current_user() -> dict | None:
    return session.get("user")


def _require_team():
    user = _current_user()
    if not user:
        return jsonify({"error": "Please sign in as team1 to access Support Desk."}), 401
    if user.get("role") != "team":
        return jsonify({"error": "Support team access required."}), 403
    return None


# --- Pages ---

@app.route("/")
def store_page():
    user = _current_user()
    if user and user.get("role") == "team":
        return redirect(url_for("support_page"))
    return render_template("store.html", user=user)


@app.route("/chat")
def chatbot_page():
    return render_template("chatbot.html", user=_current_user())


@app.route("/support")
def support_page():
    user = _current_user()
    if not user or user.get("role") != "team":
        return redirect(url_for("store_page", login="team"))
    return render_template("support.html", user=user)


# --- Part A Catalog & Offer Config APIs ---

@app.route("/api/products", methods=["GET"])
def api_products():
    return jsonify({"products": _load_all_products()})


@app.route("/api/products/<product_id>", methods=["GET"])
def api_product_detail(product_id: str):
    for p in _load_all_products():
        if p.get("id") == product_id:
            return jsonify({"product": p})
    return jsonify({"error": "Product not found."}), 404


@app.route("/api/offer", methods=["GET"])
def api_offer():
    offer_path = DATA_DIR / "offer.config.json"
    if not offer_path.exists():
        return jsonify({"active": False, "offer": None})
    cfg = json.loads(offer_path.read_text(encoding="utf-8"))
    # Optional ?date=YYYY-MM-DD lets reviewers verify auto-hide outside start/end dates
    preview_str = (request.args.get("date") or "").strip()
    today_str = preview_str if len(preview_str) == 10 else date.today().isoformat()
    active = bool(cfg.get("enabled")) and (cfg.get("start_date", "") <= today_str <= cfg.get("end_date", ""))
    return jsonify({"active": active, "checked_date": today_str, "offer": cfg})


# --- Auth APIs (SQLite users + hashed passwords + Flask session) ---

@app.route("/api/auth/me", methods=["GET"])
def api_auth_me():
    return jsonify({"user": _current_user()})


@app.route("/api/auth/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True) or {}
    user = db.authenticate_user(data.get("username", ""), data.get("password", ""))
    if not user:
        return jsonify({"error": "Invalid username or password."}), 401
    session["user"] = user
    return jsonify({"ok": True, "user": user})


@app.route("/api/auth/signup", methods=["POST"])
def api_signup():
    data = request.get_json(silent=True) or {}
    user, err = db.create_user(
        username=data.get("username", ""),
        password=data.get("password", ""),
        full_name=data.get("full_name", ""),
        phone=data.get("phone", ""),
    )
    if err:
        return jsonify({"error": err}), 400
    session["user"] = user
    return jsonify({"ok": True, "user": user}), 201


@app.route("/api/auth/logout", methods=["POST"])
def api_logout():
    session.pop("user", None)
    return jsonify({"ok": True})


# --- Customer Orders (Connected to SQLite 1,000-row orders table) ---

@app.route("/api/my-orders", methods=["GET"])
def api_my_orders():
    user = _current_user()
    if not user:
        return jsonify({"error": "Please sign in to view your orders."}), 401
    return jsonify({"orders": db.get_orders_for_phone(user["phone"])})


@app.route("/api/orders", methods=["POST"])
def api_place_order():
    user = _current_user()
    if not user:
        return jsonify({"error": "Please sign in to place an order."}), 401
    if user.get("role") == "team":
        return jsonify({"error": "Please sign in with a customer account to place orders."}), 403

    data = request.get_json(silent=True) or {}
    cart_items = data.get("items") or []
    pincode = (data.get("pincode") or "").strip()
    if not cart_items or len(pincode) != 6 or not pincode.isdigit():
        return jsonify({"error": "Add items to cart and enter a valid 6-digit pincode."}), 400

    # Re-compute totals server-side from JSON catalog (never trust client price)
    catalog = {p["id"]: p for p in _load_all_products()}
    summary_parts = []
    subtotal = 0
    for item in cart_items:
        prod = catalog.get(item.get("id"))
        qty = max(1, int(item.get("qty") or 1))
        if not prod:
            continue
        summary_parts.append(f"{prod['name'].replace('Daily Brew ', '')} x{qty}")
        subtotal += int(prod["price"]) * qty

    if not summary_parts:
        return jsonify({"error": "No valid products in cart."}), 400

    # Optional BREW15 promo code discount
    promo = (data.get("promo_code") or "").strip().upper()
    discount = int(round(subtotal * 0.15)) if promo == "BREW15" and subtotal >= 499 else 0
    total = max(0, subtotal - discount)

    order = db.create_order(
        customer_phone=user["phone"],
        customer_name=user["full_name"],
        pincode=pincode,
        items_summary=", ".join(summary_parts),
        total=total,
    )
    order["subtotal"] = subtotal
    order["discount"] = discount
    return jsonify({"ok": True, "order": order}), 201


# --- Chatbot API (Part B) ---

@app.route("/api/chat", methods=["POST"])
def api_chat():
    data = request.get_json(silent=True) or {}
    question = (data.get("question") or "").strip()
    history = data.get("history") or []
    if not question:
        return jsonify({"error": "Question is required."}), 400

    result = brew_buddy.answer(
        question,
        use_cache=True,
        allow_offline_fallback=True,
        history=history,
    )
    return jsonify(result)


@app.route("/api/chat/stream", methods=["POST"])
def api_chat_stream():
    """Server-Sent Events (SSE) streaming endpoint for Brew Buddy."""
    data = request.get_json(silent=True) or {}
    question = (data.get("question") or "").strip()
    history = data.get("history") or []
    if not question:
        return jsonify({"error": "Question is required."}), 400

    def generate():
        try:
            for event in brew_buddy.answer_stream(
                question,
                use_cache=True,
                allow_offline_fallback=True,
                history=history,
            ):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'type': 'error', 'error': str(exc)})}\n\n"

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# --- Customer Ticket API (STRICTLY scoped to logged-in user!) ---

@app.route("/api/tickets", methods=["POST"])
def api_create_ticket():
    user = _current_user()
    if not user:
        return jsonify({"error": "Please sign in to raise a support ticket."}), 401
    data = request.get_json(silent=True) or {}
    order_id = (data.get("order_id") or "").strip()
    issue = (data.get("issue") or "").strip()
    if not issue:
        return jsonify({"error": "Issue description is required."}), 400

    ticket = db.create_ticket(
        order_id=order_id,
        phone=user["phone"],
        issue=issue,
        channel="chatbot",
    )
    return jsonify({"ok": True, "ticket": ticket}), 201


@app.route("/api/my-tickets", methods=["GET"])
def api_my_tickets():
    user = _current_user()
    if not user:
        return jsonify({"error": "Please sign in to view your tickets."}), 401
    tickets = db.list_tickets(filter_mode="all", phone=user["phone"])
    return jsonify({"phone": user["phone"], "tickets": tickets})


@app.route("/api/my-tickets/<ticket_id>/status", methods=["POST"])
def api_customer_update_status(ticket_id: str):
    """Only the logged-in ticket owner can mark their ticket resolved or reopen it."""
    user = _current_user()
    if not user:
        return jsonify({"error": "Please sign in first."}), 401
    data = request.get_json(silent=True) or {}
    new_status = (data.get("status") or "").strip().lower()
    if new_status not in ("open", "resolved"):
        return jsonify({"error": "Status must be 'open' or 'resolved'."}), 400
    updated = db.update_ticket_status_by_customer(ticket_id, user["phone"], new_status)
    if not updated:
        return jsonify({"error": "Ticket not found for your account."}), 404
    return jsonify({"ok": True, "updated": updated})


# --- Support Team Dashboard API (Part C — team role required!) ---

@app.route("/api/support/stats", methods=["GET"])
def api_support_stats():
    err = _require_team()
    if err:
        return err
    channel = (request.args.get("channel") or "chatbot").strip()
    return jsonify(db.get_dashboard_stats(channel=channel))


@app.route("/api/support/search", methods=["GET"])
def api_support_search():
    err = _require_team()
    if err:
        return err
    query = (request.args.get("q") or "").strip()
    return jsonify(db.search_orders(query))


@app.route("/api/support/suggest", methods=["GET"])
def api_support_suggest():
    err = _require_team()
    if err:
        return err
    query = (request.args.get("q") or "").strip()
    return jsonify({"suggestions": db.suggest_customers(query, limit=8)})


@app.route("/api/support/delayed", methods=["GET"])
def api_support_delayed():
    err = _require_team()
    if err:
        return err
    return jsonify({"orders": db.list_delayed_orders(limit=100)})


@app.route("/api/support/orders/recent", methods=["GET"])
def api_support_recent_orders():
    err = _require_team()
    if err:
        return err
    status = (request.args.get("status") or "").strip()
    return jsonify({"orders": db.get_recent_orders(limit=200, status=status)})


@app.route("/api/support/orders/<order_id>", methods=["POST"])
def api_support_update_order(order_id: str):
    """Team-only endpoint to update order status, courier, and AWB."""
    err = _require_team()
    if err:
        return err
    data = request.get_json(silent=True) or {}
    updated = db.update_order(
        order_id=order_id,
        status=data.get("status", ""),
        courier=data.get("courier", ""),
        awb=data.get("awb", ""),
    )
    if not updated:
        return jsonify({"error": "Order not found or invalid status."}), 400
    return jsonify({"ok": True, "order": updated})


@app.route("/api/support/tickets", methods=["GET"])
def api_support_tickets():
    err = _require_team()
    if err:
        return err
    filter_mode = (request.args.get("filter") or "all").strip()
    channel = (request.args.get("channel") or "chatbot").strip()
    return jsonify({"tickets": db.list_tickets(filter_mode=filter_mode, channel=channel)})


@app.route("/api/support/offer", methods=["GET", "POST"])
def api_support_offer():
    """Team-only endpoint to view/update part_a/data/offer.config.json."""
    err = _require_team()
    if err:
        return err
    offer_path = DATA_DIR / "offer.config.json"
    if request.method == "GET":
        cfg = json.loads(offer_path.read_text(encoding="utf-8")) if offer_path.exists() else {}
        today_str = date.today().isoformat()
        active = bool(cfg.get("enabled")) and (cfg.get("start_date", "") <= today_str <= cfg.get("end_date", ""))
        return jsonify({"offer": cfg, "active": active, "today": today_str})

    data = request.get_json(silent=True) or {}
    start_d = (data.get("start_date") or "").strip()
    end_d = (data.get("end_date") or "").strip()
    text = (data.get("text") or "").strip()
    if not text or len(start_d) != 10 or len(end_d) != 10:
        return jsonify({"error": "Banner text, start date, and end date (YYYY-MM-DD) are required."}), 400
    if start_d > end_d:
        return jsonify({"error": "Start date cannot be after end date."}), 400

    cfg = {
        "enabled": bool(data.get("enabled", True)),
        "badge": (data.get("badge") or "LIMITED OFFER").strip(),
        "text": text,
        "code": (data.get("code") or "").strip().upper(),
        "start_date": start_d,
        "end_date": end_d,
    }
    offer_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    today_str = date.today().isoformat()
    active = cfg["enabled"] and (start_d <= today_str <= end_d)
    return jsonify({"ok": True, "offer": cfg, "active": active, "today": today_str})


@app.route("/api/support/tickets/<ticket_id>/reply", methods=["POST"])
def api_support_reply(ticket_id: str):
    err = _require_team()
    if err:
        return err
    data = request.get_json(silent=True) or {}
    reply_body = (data.get("reply") or "").strip()
    if not reply_body:
        return jsonify({"error": "Reply message is required."}), 400
    updated = db.reply_to_ticket(ticket_id=ticket_id, reply_body=reply_body)
    if not updated:
        return jsonify({"error": "Ticket not found."}), 404
    return jsonify({"ok": True, "updated": updated})


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "0") == "1"
    app.run(host="127.0.0.1", port=port, debug=debug)
