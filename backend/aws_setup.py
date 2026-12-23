"""Create the DynamoDB tables and an SNS topic. Run once using an AWS admin/setup profile."""
import os
import boto3
from dotenv import load_dotenv
load_dotenv()
region = os.getenv("AWS_REGION", "ap-south-1")
ddb = boto3.client("dynamodb", region_name=region)
sns = boto3.client("sns", region_name=region)

tables = [
    ("FoodDeliveryUsers", "user_id"),
    ("FoodDeliveryRestaurants", "restaurant_id"),
    ("FoodDeliveryMenu", "item_id"),
    ("FoodDeliveryOrders", "order_id"),
]
for name, key in tables:
    try:
        ddb.describe_table(TableName=name)
        print(f"Exists: {name}")
    except ddb.exceptions.ResourceNotFoundException:
        ddb.create_table(
            TableName=name,
            KeySchema=[{"AttributeName": key, "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": key, "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST"
        )
        print(f"Creating: {name}")
for name, _ in tables:
    waiter = ddb.get_waiter("table_exists")
    waiter.wait(TableName=name)
    print(f"Ready: {name}")

topic_name = "FoodDeliveryOrderNotifications"
topics = sns.list_topics().get("Topics", [])
topic_arn = next((t["TopicArn"] for t in topics if t["TopicArn"].endswith(":" + topic_name)), None)
if not topic_arn:
    topic_arn = sns.create_topic(Name=topic_name)["TopicArn"]
print("\nSNS_TOPIC_ARN=" + topic_arn)
print("Copy this ARN into backend/.env")
