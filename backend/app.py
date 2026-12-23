import os
from datetime import datetime, timedelta, timezone
from functools import wraps
from uuid import uuid4

import boto3
from boto3.dynamodb.conditions import Attr
from decimal import Decimal
from flask.json.provider import DefaultJSONProvider
import jwt
from botocore.exceptions import ClientError
from dotenv import load_dotenv
from flask import Flask, jsonify, request, g
from flask_cors import CORS
from werkzeug.security import generate_password_hash, check_password_hash

load_dotenv()

class DecimalJSONProvider(DefaultJSONProvider):
    @staticmethod
    def default(obj):
        if isinstance(obj, Decimal):
            return float(obj)
        return DefaultJSONProvider.default(obj)

app = Flask(__name__)
app.json = DecimalJSONProvider(app)
app.config["SECRET_KEY"] = os.getenv("JWT_SECRET", "development-only-change-me")
CORS(app, origins=os.getenv("FRONTEND_ORIGIN", "http://localhost:5173").split(","))

REGION = os.getenv("AWS_REGION", "ap-south-1")
USERS_TABLE = os.getenv("USERS_TABLE", "FoodDeliveryUsers")
RESTAURANTS_TABLE = os.getenv("RESTAURANTS_TABLE", "FoodDeliveryRestaurants")
MENU_TABLE = os.getenv("MENU_TABLE", "FoodDeliveryMenu")
ORDERS_TABLE = os.getenv("ORDERS_TABLE", "FoodDeliveryOrders")
SNS_TOPIC_ARN = os.getenv("SNS_TOPIC_ARN", "")

# boto3 automatically uses the EC2 instance profile on EC2.
# For local development, configure credentials with `aws configure`.
dynamodb = boto3.resource("dynamodb", region_name=REGION)
sns = boto3.client("sns", region_name=REGION)

users = dynamodb.Table(USERS_TABLE)
restaurants = dynamodb.Table(RESTAURANTS_TABLE)
menu = dynamodb.Table(MENU_TABLE)
orders = dynamodb.Table(ORDERS_TABLE)

ROLES = {"customer", "restaurant", "delivery"}
ORDER_STATUSES = {
    "PLACED", "ACCEPTED", "PREPARING", "READY",
    "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"
}

def now_iso():
    return datetime.now(timezone.utc).isoformat()

def response_error(message, status=400):
    return jsonify({"error": message}), status

def publish_notification(subject, message):
    if not SNS_TOPIC_ARN:
        app.logger.info("SNS_TOPIC_ARN not configured; notification skipped: %s", subject)
        return
    try:
        sns.publish(TopicArn=SNS_TOPIC_ARN, Subject=subject[:100], Message=message)
    except ClientError:
        app.logger.exception("SNS publish failed")
        # Order processing should still succeed if notification delivery fails.

def token_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return response_error("Authentication token is required.", 401)
        try:
            payload = jwt.decode(header.split(" ", 1)[1], app.config["SECRET_KEY"], algorithms=["HS256"])
            g.user = {"user_id": payload["user_id"], "role": payload["role"], "name": payload["name"]}
        except jwt.ExpiredSignatureError:
            return response_error("Session expired. Please log in again.", 401)
        except (jwt.InvalidTokenError, KeyError):
            return response_error("Invalid authentication token.", 401)
        return fn(*args, **kwargs)
    return wrapper

def roles_required(*allowed):
    def decorator(fn):
        @wraps(fn)
        @token_required
        def wrapper(*args, **kwargs):
            if g.user["role"] not in allowed:
                return response_error("You do not have permission to perform this action.", 403)
            return fn(*args, **kwargs)
        return wrapper
    return decorator

def get_user(user_id):
    result = users.get_item(Key={"user_id": user_id})
    return result.get("Item")

def get_order(order_id):
    result = orders.get_item(Key={"order_id": order_id})
    return result.get("Item")

@app.get("/api/health")
def health():
    return jsonify({"status": "ok", "service": "food-delivery-api"})

@app.post("/api/auth/register")
def register():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    role = str(data.get("role", "customer")).lower()
    if not name or not email or len(password) < 8:
        return response_error("Name, email and a password of at least 8 characters are required.")
    if role not in ROLES:
        return response_error("Role must be customer, restaurant or delivery.")
    if role == "restaurant" and not str(data.get("restaurant_name", "")).strip():
        return response_error("Restaurant name is required for restaurant accounts.")
    existing = users.scan(
        FilterExpression=Attr("email").eq(email),
        ProjectionExpression="user_id"
    ).get("Items", [])
    if existing:
        return response_error("An account with this email already exists.", 409)

    user_id = str(uuid4())
    item = {
        "user_id": user_id, "name": name, "email": email,
        "password_hash": generate_password_hash(password),
        "role": role, "created_at": now_iso(), "active": True
    }
    users.put_item(Item=item, ConditionExpression="attribute_not_exists(user_id)")
    if role == "restaurant":
        restaurants.put_item(Item={
            "restaurant_id": user_id, "owner_id": user_id,
            "name": str(data["restaurant_name"]).strip(),
            "description": str(data.get("description", "Fresh food, delivered with care.")),
            "address": str(data.get("address", "")),
            "is_open": True, "created_at": now_iso()
        })
    return jsonify({"message": "Registration successful. Please log in."}), 201

@app.post("/api/auth/login")
def login():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    matches = users.scan(
        FilterExpression=Attr("email").eq(email)
    ).get("Items", [])
    user = matches[0] if matches else None
    if not user or not check_password_hash(user["password_hash"], password) or not user.get("active", True):
        return response_error("Invalid email or password.", 401)
    token = jwt.encode({
        "user_id": user["user_id"], "role": user["role"], "name": user["name"],
        "exp": datetime.now(timezone.utc) + timedelta(hours=12)
    }, app.config["SECRET_KEY"], algorithm="HS256")
    return jsonify({
        "token": token,
        "user": {"user_id": user["user_id"], "name": user["name"], "email": user["email"], "role": user["role"]}
    })

@app.get("/api/me")
@token_required
def me():
    return jsonify(g.user)

@app.get("/api/restaurants")
def list_restaurants():
    items = restaurants.scan().get("Items", [])
    return jsonify([{
        "restaurant_id": x["restaurant_id"], "name": x["name"],
        "description": x.get("description", ""), "address": x.get("address", ""),
        "is_open": x.get("is_open", True)
    } for x in items if x.get("is_open", True)])

@app.get("/api/restaurants/<restaurant_id>/menu")
def restaurant_menu(restaurant_id):
    result = menu.scan(FilterExpression=Attr("restaurant_id").eq(restaurant_id))
    return jsonify([x for x in result.get("Items", []) if x.get("available", True)])

@app.post("/api/menu")
@roles_required("restaurant")
def add_menu_item():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    try:
        price = float(data.get("price"))
    except (TypeError, ValueError):
        return response_error("A valid price is required.")
    if not name or price <= 0:
        return response_error("Food name and a positive price are required.")
    item = {
        "item_id": str(uuid4()), "restaurant_id": g.user["user_id"],
        "name": name, "description": str(data.get("description", "")),
        "price": Decimal(str(price)), "available": True, "created_at": now_iso()
    }
    menu.put_item(Item=item)
    return jsonify(item), 201

@app.patch("/api/menu/<item_id>")
@roles_required("restaurant")
def update_menu_item(item_id):
    data = request.get_json(silent=True) or {}
    found = menu.get_item(Key={"item_id": item_id}).get("Item")
    if not found or found["restaurant_id"] != g.user["user_id"]:
        return response_error("Menu item not found.", 404)
    allowed = {}
    if "name" in data and str(data["name"]).strip():
        allowed["name"] = str(data["name"]).strip()
    if "description" in data:
        allowed["description"] = str(data["description"])
    if "available" in data:
        allowed["available"] = bool(data["available"])
    if "price" in data:
        try:
            price = float(data["price"])
            if price <= 0: raise ValueError()
            allowed["price"] = Decimal(str(price))
        except (TypeError, ValueError):
            return response_error("Price must be a positive number.")
    if not allowed:
        return response_error("No valid fields supplied.")
    expr_names = {f"#{k}": k for k in allowed}
    expr_values = {f":{k}": v for k, v in allowed.items()}
    update_expr = "SET " + ", ".join(f"#{k} = :{k}" for k in allowed)
    menu.update_item(Key={"item_id": item_id}, UpdateExpression=update_expr,
                     ExpressionAttributeNames=expr_names, ExpressionAttributeValues=expr_values)
    return jsonify({"message": "Menu item updated."})

@app.post("/api/orders")
@roles_required("customer")
def create_order():
    data = request.get_json(silent=True) or {}
    restaurant_id = str(data.get("restaurant_id", ""))
    cart = data.get("items", [])
    address = str(data.get("delivery_address", "")).strip()
    if not restaurant_id or not isinstance(cart, list) or not cart or not address:
        return response_error("Restaurant, at least one item and delivery address are required.")
    restaurant = restaurants.get_item(Key={"restaurant_id": restaurant_id}).get("Item")
    if not restaurant or not restaurant.get("is_open", True):
        return response_error("Restaurant is unavailable.", 404)

    order_items, total = [], 0.0
    for line in cart:
        item_id = str(line.get("item_id", ""))
        try:
            quantity = int(line.get("quantity", 1))
        except (TypeError, ValueError):
            return response_error("Invalid item quantity.")
        item = menu.get_item(Key={"item_id": item_id}).get("Item")
        if not item or item["restaurant_id"] != restaurant_id or not item.get("available", True):
            return response_error("One or more menu items are unavailable.")
        if quantity < 1 or quantity > 20:
            return response_error("Quantity must be between 1 and 20.")
        subtotal = Decimal(str(item["price"])) * quantity
        total += subtotal
        order_items.append({
            "item_id": item_id, "name": item["name"],
            "price": Decimal(str(item["price"])), "quantity": quantity, "subtotal": subtotal
        })

    order_id = str(uuid4())
    order = {
        "order_id": order_id, "customer_id": g.user["user_id"],
        "customer_name": g.user["name"], "restaurant_id": restaurant_id,
        "restaurant_name": restaurant["name"], "items": order_items,
        "total": total.quantize(Decimal("0.01")), "payment_method": "COD",
        "payment_status": "PAY_ON_DELIVERY", "delivery_address": address,
        "status": "PLACED", "delivery_partner_id": "",
        "created_at": now_iso(), "updated_at": now_iso()
    }
    orders.put_item(Item=order)
    publish_notification("New food order", f"Order {order_id} placed at {restaurant['name']}.")
    return jsonify(order), 201

@app.get("/api/orders/my")
@token_required
def my_orders():
    role = g.user["role"]
    if role == "customer":
        field, value = "customer_id", g.user["user_id"]
    elif role == "restaurant":
        field, value = "restaurant_id", g.user["user_id"]
    else:
        field, value = "delivery_partner_id", g.user["user_id"]
    result = orders.scan(FilterExpression=Attr(field).eq(value))
    items = result.get("Items", [])
    return jsonify(sorted(items, key=lambda x: x.get("created_at", ""), reverse=True))

@app.get("/api/orders/available")
@roles_required("delivery")
def available_orders():
    result = orders.scan(
        FilterExpression=Attr("status").eq("READY") & (
            Attr("delivery_partner_id").not_exists() | Attr("delivery_partner_id").eq("")
        )
    )
    return jsonify(result.get("Items", []))

@app.patch("/api/orders/<order_id>/status")
@token_required
def update_order_status(order_id):
    data = request.get_json(silent=True) or {}
    new_status = str(data.get("status", "")).upper()
    if new_status not in ORDER_STATUSES:
        return response_error("Invalid order status.")
    order = get_order(order_id)
    if not order:
        return response_error("Order not found.", 404)

    role = g.user["role"]
    current = order["status"]
    if role == "restaurant":
        if order["restaurant_id"] != g.user["user_id"]:
            return response_error("This order does not belong to your restaurant.", 403)
        transitions = {"PLACED": {"ACCEPTED", "CANCELLED"}, "ACCEPTED": {"PREPARING"}, "PREPARING": {"READY"}}
        if new_status not in transitions.get(current, set()):
            return response_error(f"Cannot change {current} to {new_status}.")
    elif role == "delivery":
        if new_status == "OUT_FOR_DELIVERY" and current == "READY" and not order.get("delivery_partner_id"):
            # Claim and start delivery in one update; conditional write prevents two riders claiming it.
            try:
                orders.update_item(
                    Key={"order_id": order_id},
                    UpdateExpression="SET delivery_partner_id=:pid, #s=:status, updated_at=:now",
                    ConditionExpression="#s=:ready AND (attribute_not_exists(delivery_partner_id) OR delivery_partner_id=:empty)",
                    ExpressionAttributeNames={"#s": "status"},
                    ExpressionAttributeValues={":pid": g.user["user_id"], ":status": new_status,
                                                ":ready": "READY", ":empty": "", ":now": now_iso()}
                )
            except ClientError as e:
                if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                    return response_error("This order has already been claimed.", 409)
                raise
            publish_notification("Delivery started", f"Order {order_id} is out for delivery.")
            return jsonify({"message": "Order claimed. Delivery started."})
        if order.get("delivery_partner_id") != g.user["user_id"] or current != "OUT_FOR_DELIVERY" or new_status != "DELIVERED":
            return response_error("You can only mark your assigned delivery as delivered.", 403)
    elif role == "customer":
        if order["customer_id"] != g.user["user_id"] or current != "PLACED" or new_status != "CANCELLED":
            return response_error("You can only cancel your own order before restaurant acceptance.", 403)
    else:
        return response_error("Not authorized.", 403)

    orders.update_item(
        Key={"order_id": order_id},
        UpdateExpression="SET #s=:status, updated_at=:now",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":status": new_status, ":now": now_iso()}
    )
    publish_notification("Order status updated", f"Order {order_id} status: {new_status}.")
    return jsonify({"message": f"Order status updated to {new_status}."})

@app.errorhandler(404)
def not_found(_):
    return response_error("API endpoint not found.", 404)

@app.errorhandler(Exception)
def handle_exception(error):
    app.logger.exception("Unhandled server error: %s", error)
    return response_error("Internal server error. Check backend logs.", 500)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=os.getenv("FLASK_DEBUG") == "1")
