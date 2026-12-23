"""CloudBite food delivery API. SQLite is the default local database; SNS is optional."""
import json, os, sqlite3
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from functools import wraps
from pathlib import Path
from uuid import uuid4

import jwt
from dotenv import load_dotenv
from flask import Flask, g, jsonify, request
from flask_cors import CORS
from werkzeug.security import generate_password_hash, check_password_hash

load_dotenv()
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("DATABASE_PATH", str(BASE_DIR / "food_delivery.db"))).expanduser()
app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("JWT_SECRET", "local-development-secret-change-before-deploy")
CORS(app, origins=os.getenv("FRONTEND_ORIGIN", "http://localhost:5173").split(","))
ROLES = {"customer", "restaurant", "delivery"}
ORDER_STATUSES = {"PLACED", "ACCEPTED", "PREPARING", "READY", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"}


def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def init_db():
    with connect() as db:
        db.executescript('''
        CREATE TABLE IF NOT EXISTS users (
          user_id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
          password_hash TEXT NOT NULL, role TEXT NOT NULL, created_at TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS restaurants (
          restaurant_id TEXT PRIMARY KEY, owner_id TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
          description TEXT DEFAULT '', address TEXT DEFAULT '', is_open INTEGER NOT NULL DEFAULT 1,
          created_at TEXT NOT NULL, FOREIGN KEY(owner_id) REFERENCES users(user_id)
        );
        CREATE TABLE IF NOT EXISTS menu (
          item_id TEXT PRIMARY KEY, restaurant_id TEXT NOT NULL, name TEXT NOT NULL,
          description TEXT DEFAULT '', price REAL NOT NULL CHECK(price > 0), available INTEGER NOT NULL DEFAULT 1,
          created_at TEXT NOT NULL, FOREIGN KEY(restaurant_id) REFERENCES restaurants(restaurant_id)
        );
        CREATE TABLE IF NOT EXISTS orders (
          order_id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, customer_name TEXT NOT NULL,
          restaurant_id TEXT NOT NULL, restaurant_name TEXT NOT NULL, items_json TEXT NOT NULL,
          total REAL NOT NULL, payment_method TEXT NOT NULL DEFAULT 'COD', payment_status TEXT NOT NULL,
          delivery_address TEXT NOT NULL, status TEXT NOT NULL, delivery_partner_id TEXT DEFAULT '',
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
          FOREIGN KEY(customer_id) REFERENCES users(user_id), FOREIGN KEY(restaurant_id) REFERENCES restaurants(restaurant_id)
        );
        CREATE INDEX IF NOT EXISTS idx_menu_restaurant ON menu(restaurant_id);
        CREATE INDEX IF NOT EXISTS idx_orders_customer ON orders(customer_id);
        CREATE INDEX IF NOT EXISTS idx_orders_restaurant ON orders(restaurant_id);
        CREATE INDEX IF NOT EXISTS idx_orders_delivery ON orders(delivery_partner_id);
        ''')


def now_iso(): return datetime.now(timezone.utc).isoformat()
def error(message, status=400): return jsonify({"error": message}), status

def row_user(row):
    if not row: return None
    d = dict(row); d.pop("password_hash", None); d["active"] = bool(d.get("active", 1)); return d

def row_restaurant(row):
    if not row: return None
    d = dict(row); d["is_open"] = bool(d["is_open"]); return d

def row_menu(row):
    if not row: return None
    d = dict(row); d["available"] = bool(d["available"]); d["price"] = float(d["price"]); return d

def row_order(row):
    if not row: return None
    d = dict(row); d["items"] = json.loads(d.pop("items_json")); d["total"] = float(d["total"]); return d

def publish_notification(subject, message):
    """Best-effort optional SNS notification; local app works without AWS."""
    topic = os.getenv("SNS_TOPIC_ARN", "").strip()
    if not topic: return
    try:
        import boto3
        boto3.client("sns", region_name=os.getenv("AWS_REGION", "ap-south-1")).publish(
            TopicArn=topic, Subject=subject[:100], Message=message)
    except Exception:
        app.logger.exception("Optional SNS notification failed; business operation remains successful")


def token_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "): return error("Authentication token is required.", 401)
        try:
            payload = jwt.decode(header.split(" ", 1)[1], app.config["SECRET_KEY"], algorithms=["HS256"])
            g.user = {"user_id": payload["user_id"], "role": payload["role"], "name": payload["name"]}
        except jwt.ExpiredSignatureError: return error("Session expired. Please log in again.", 401)
        except (jwt.InvalidTokenError, KeyError): return error("Invalid authentication token.", 401)
        return fn(*args, **kwargs)
    return wrapper


def roles_required(*allowed):
    def decorator(fn):
        @wraps(fn)
        @token_required
        def wrapper(*args, **kwargs):
            if g.user["role"] not in allowed: return error("You do not have permission to perform this action.", 403)
            return fn(*args, **kwargs)
        return wrapper
    return decorator


@app.get("/api/health")
def health(): return jsonify({"status": "ok", "service": "food-delivery-api", "database": "sqlite"})


@app.post("/api/auth/register")
def register():
    data = request.get_json(silent=True) or {}
    name, email, password = str(data.get("name", "")).strip(), str(data.get("email", "")).strip().lower(), str(data.get("password", ""))
    role = str(data.get("role", "customer")).lower()
    if not name or not email or len(password) < 8: return error("Name, email and a password of at least 8 characters are required.")
    if role not in ROLES: return error("Role must be customer, restaurant or delivery.")
    restaurant_name = str(data.get("restaurant_name", "")).strip()
    if role == "restaurant" and not restaurant_name: return error("Restaurant name is required for restaurant accounts.")
    uid, stamp = str(uuid4()), now_iso()
    try:
        with connect() as db:
            db.execute("INSERT INTO users(user_id,name,email,password_hash,role,created_at) VALUES(?,?,?,?,?,?)",
                       (uid, name, email, generate_password_hash(password), role, stamp))
            if role == "restaurant":
                db.execute("INSERT INTO restaurants(restaurant_id,owner_id,name,description,address,created_at) VALUES(?,?,?,?,?,?)",
                           (uid, uid, restaurant_name, str(data.get("description", "Fresh food, delivered with care.")), str(data.get("address", "")), stamp))
    except sqlite3.IntegrityError:
        return error("An account with this email already exists.", 409)
    return jsonify({"message": "Registration successful. Please log in."}), 201


@app.post("/api/auth/login")
def login():
    data = request.get_json(silent=True) or {}; email = str(data.get("email", "")).strip().lower()
    with connect() as db: row = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    user = row_user(row)
    if not row or not check_password_hash(row["password_hash"], str(data.get("password", ""))) or not user["active"]:
        return error("Invalid email or password.", 401)
    token = jwt.encode({"user_id": user["user_id"], "role": user["role"], "name": user["name"],
                        "exp": datetime.now(timezone.utc) + timedelta(hours=12)}, app.config["SECRET_KEY"], algorithm="HS256")
    return jsonify({"token": token, "user": {k: user[k] for k in ("user_id", "name", "email", "role")}})


@app.get("/api/me")
@token_required
def me(): return jsonify(g.user)


@app.get("/api/restaurants")
def list_restaurants():
    with connect() as db: rows = db.execute("SELECT * FROM restaurants WHERE is_open=1 ORDER BY name").fetchall()
    return jsonify([row_restaurant(x) for x in rows])


@app.get("/api/restaurants/<restaurant_id>/menu")
def restaurant_menu(restaurant_id):
    with connect() as db: rows = db.execute("SELECT * FROM menu WHERE restaurant_id=? AND available=1 ORDER BY name", (restaurant_id,)).fetchall()
    return jsonify([row_menu(x) for x in rows])


@app.get("/api/menu/my")
@roles_required("restaurant")
def my_menu():
    with connect() as db: rows = db.execute("SELECT * FROM menu WHERE restaurant_id=? ORDER BY created_at DESC", (g.user["user_id"],)).fetchall()
    return jsonify([row_menu(x) for x in rows])


@app.post("/api/menu")
@roles_required("restaurant")
def add_menu_item():
    data = request.get_json(silent=True) or {}; name = str(data.get("name", "")).strip()
    try: price = Decimal(str(data.get("price")))
    except (InvalidOperation, TypeError, ValueError): return error("A valid price is required.")
    if not name or not price.is_finite() or price <= 0: return error("Food name and a positive price are required.")
    item = {"item_id": str(uuid4()), "restaurant_id": g.user["user_id"], "name": name,
            "description": str(data.get("description", "")), "price": float(price), "available": True, "created_at": now_iso()}
    with connect() as db:
        db.execute("INSERT INTO menu VALUES(?,?,?,?,?,?,?)", (item["item_id"], item["restaurant_id"], item["name"], item["description"], item["price"], 1, item["created_at"]))
    return jsonify(item), 201


@app.patch("/api/menu/<item_id>")
@roles_required("restaurant")
def update_menu_item(item_id):
    data = request.get_json(silent=True) or {}
    with connect() as db:
        row = db.execute("SELECT * FROM menu WHERE item_id=? AND restaurant_id=?", (item_id, g.user["user_id"])).fetchone()
        if not row: return error("Menu item not found.", 404)
        fields, values = [], []
        if "name" in data and str(data["name"]).strip(): fields.append("name=?"); values.append(str(data["name"]).strip())
        if "description" in data: fields.append("description=?"); values.append(str(data["description"]))
        if "available" in data: fields.append("available=?"); values.append(1 if data["available"] else 0)
        if "price" in data:
            try: price = Decimal(str(data["price"]))
            except (InvalidOperation, TypeError, ValueError): return error("Price must be a positive number.")
            if not price.is_finite() or price <= 0: return error("Price must be a positive number.")
            fields.append("price=?"); values.append(float(price))
        if not fields: return error("No valid fields supplied.")
        values.extend([item_id, g.user["user_id"]])
        db.execute(f"UPDATE menu SET {', '.join(fields)} WHERE item_id=? AND restaurant_id=?", values)
    return jsonify({"message": "Menu item updated."})


@app.post("/api/orders")
@roles_required("customer")
def create_order():
    data = request.get_json(silent=True) or {}; rid = str(data.get("restaurant_id", "")); cart = data.get("items", [])
    address = str(data.get("delivery_address", "")).strip()
    if not rid or not isinstance(cart, list) or not cart or not address: return error("Restaurant, at least one item and delivery address are required.")
    with connect() as db:
        restaurant = db.execute("SELECT * FROM restaurants WHERE restaurant_id=? AND is_open=1", (rid,)).fetchone()
        if not restaurant: return error("Restaurant is unavailable.", 404)
        order_items, total = [], Decimal("0.00")
        for line in cart:
            if not isinstance(line, dict): return error("Invalid item in cart.")
            item_id = str(line.get("item_id", ""))
            try: quantity = int(line.get("quantity", 1))
            except (TypeError, ValueError): return error("Invalid item quantity.")
            item = db.execute("SELECT * FROM menu WHERE item_id=? AND restaurant_id=? AND available=1", (item_id, rid)).fetchone()
            if not item: return error("One or more menu items are unavailable.")
            if quantity < 1 or quantity > 20: return error("Quantity must be between 1 and 20.")
            subtotal = Decimal(str(item["price"])) * quantity; total += subtotal
            order_items.append({"item_id": item_id, "name": item["name"], "price": float(item["price"]), "quantity": quantity, "subtotal": float(subtotal)})
        oid, stamp = str(uuid4()), now_iso()
        order = {"order_id": oid, "customer_id": g.user["user_id"], "customer_name": g.user["name"],
                 "restaurant_id": rid, "restaurant_name": restaurant["name"], "items": order_items,
                 "total": float(total.quantize(Decimal("0.01"))), "payment_method": "COD", "payment_status": "PAY_ON_DELIVERY",
                 "delivery_address": address, "status": "PLACED", "delivery_partner_id": "", "created_at": stamp, "updated_at": stamp}
        db.execute("INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (oid, order["customer_id"], order["customer_name"], rid,
            order["restaurant_name"], json.dumps(order_items), order["total"], "COD", "PAY_ON_DELIVERY", address, "PLACED", "", stamp, stamp))
    publish_notification("New food order", f"Order {oid} placed at {restaurant['name']}.")
    return jsonify(order), 201


@app.get("/api/orders/my")
@token_required
def my_orders():
    role = g.user["role"]
    field = {"customer": "customer_id", "restaurant": "restaurant_id", "delivery": "delivery_partner_id"}[role]
    with connect() as db: rows = db.execute(f"SELECT * FROM orders WHERE {field}=? ORDER BY created_at DESC", (g.user["user_id"],)).fetchall()
    return jsonify([row_order(x) for x in rows])


@app.get("/api/orders/available")
@roles_required("delivery")
def available_orders():
    with connect() as db: rows = db.execute("SELECT * FROM orders WHERE status='READY' AND (delivery_partner_id='' OR delivery_partner_id IS NULL) ORDER BY created_at").fetchall()
    return jsonify([row_order(x) for x in rows])


@app.patch("/api/orders/<order_id>/status")
@token_required
def update_order_status(order_id):
    data = request.get_json(silent=True) or {}; new = str(data.get("status", "")).upper()
    if new not in ORDER_STATUSES: return error("Invalid order status.")
    with connect() as db:
        row = db.execute("SELECT * FROM orders WHERE order_id=?", (order_id,)).fetchone()
        if not row: return error("Order not found.", 404)
        order = row_order(row); role, current = g.user["role"], order["status"]; partner = order.get("delivery_partner_id") or ""
        if role == "restaurant":
            if order["restaurant_id"] != g.user["user_id"]: return error("This order does not belong to your restaurant.", 403)
            transitions = {"PLACED": {"ACCEPTED", "CANCELLED"}, "ACCEPTED": {"PREPARING"}, "PREPARING": {"READY"}}
            if new not in transitions.get(current, set()): return error(f"Cannot change {current} to {new}.")
        elif role == "delivery":
            if new == "OUT_FOR_DELIVERY" and current == "READY" and not partner:
                cur = db.execute("UPDATE orders SET delivery_partner_id=?,status=?,updated_at=? WHERE order_id=? AND status='READY' AND (delivery_partner_id='' OR delivery_partner_id IS NULL)",
                                 (g.user["user_id"], new, now_iso(), order_id))
                if cur.rowcount != 1: return error("This order has already been claimed.", 409)
                publish_notification("Delivery started", f"Order {order_id} is out for delivery.")
                return jsonify({"message": "Order claimed. Delivery started."})
            if partner != g.user["user_id"] or current != "OUT_FOR_DELIVERY" or new != "DELIVERED": return error("You can only mark your assigned delivery as delivered.", 403)
        elif role == "customer":
            if order["customer_id"] != g.user["user_id"] or current != "PLACED" or new != "CANCELLED": return error("You can only cancel your own order before restaurant acceptance.", 403)
        else: return error("Not authorized.", 403)
        db.execute("UPDATE orders SET status=?,updated_at=? WHERE order_id=?", (new, now_iso(), order_id))
    publish_notification("Order status updated", f"Order {order_id} status: {new}.")
    return jsonify({"message": f"Order status updated to {new}."})


@app.errorhandler(404)
def not_found(_): return error("API endpoint not found.", 404)

@app.errorhandler(Exception)
def handle_exception(exc):
    app.logger.exception("Unhandled server error: %s", exc)
    return error("Internal server error. Check backend logs.", 500)

init_db()
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=os.getenv("FLASK_DEBUG") == "1")
