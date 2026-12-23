"""Synthetic Multi-Source E-Commerce Data Generator.

Generates realistic relational and stream data:
- Customer master data (JSON)
- Product catalog data (JSON)
- Transactional sales orders (CSV)
- Web clickstream behavior logs (JSONL)

Includes controlled anomaly injection (outliers, nulls, duplicates)
for DataOps quality gate testing and quarantine routing.
"""

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

from config.settings import settings

CATEGORIES = {
    "Electronics": [
        ("Pro Wireless Headphones", 149.99),
        ("Mechanical Gaming Keyboard", 89.99),
        ("Ergonomic Vertical Mouse", 49.99),
        ("4K Ultra HD Monitor 27-inch", 329.99),
        ("Portable Bluetooth Speaker", 59.99),
    ],
    "Fashion": [
        ("Organic Cotton T-Shirt", 24.99),
        ("Slim-Fit Denim Jeans", 59.99),
        ("Water-Resistant Windbreaker", 79.99),
        ("Classic Leather Sneakers", 89.99),
        ("Thermal Winter Beanie", 19.99),
    ],
    "Home & Kitchen": [
        ("Stainless Steel Espresso Machine", 199.99),
        ("Smart Air Purifier HEPA", 129.99),
        ("Non-Stick Ceramic Frying Pan", 39.99),
        ("Robot Vacuum Cleaner", 249.99),
        ("Insulated Travel Tumbler 750ml", 22.99),
    ],
    "Sports & Outdoors": [
        ("High-Grip Yoga Mat", 29.99),
        ("Adjustable Dumbbell Set", 119.99),
        ("Trail Running Hydration Pack", 49.99),
        ("Compact Camping Tent 2P", 139.99),
        ("Carbon Fiber Trekking Poles", 34.99),
    ],
}

COUNTRIES = ["France", "Germany", "Morocco", "USA", "Canada", "Spain", "UK", "Japan"]
SEGMENTS = ["Consumer", "Corporate", "Small Business", "VIP"]
PAYMENT_METHODS = ["credit_card", "paypal", "apple_pay", "bank_transfer", "crypto"]
ORDER_STATUSES = ["completed", "shipped", "processing", "cancelled", "returned"]
EVENT_TYPES = ["page_view", "search", "view_item", "add_to_cart", "checkout", "purchase"]


class ECommerceDataGenerator:
    """Generates synthetic e-commerce sales and web behavior data with anomalies."""

    def __init__(self, target_dir: Path = settings.incoming_dir):
        self.target_dir = Path(target_dir)
        self.target_dir.mkdir(parents=True, exist_ok=True)

    def generate_products(self) -> List[Dict[str, Any]]:
        """Generate static product catalog."""
        products = []
        product_idx = 101
        for category, items in CATEGORIES.items():
            for title, price in items:
                products.append(
                    {
                        "product_id": f"PROD-{product_idx}",
                        "title": title,
                        "category": category,
                        "price": price,
                        "in_stock": True,
                        "created_at": (datetime.now(timezone.utc) - timedelta(days=90)).isoformat(),
                    }
                )
                product_idx += 1
        return products

    def generate_customers(self, count: int = 50) -> List[Dict[str, Any]]:
        """Generate customer master records with minor anomalies."""
        customers = []
        first_names = [
            "Lina", "Adam", "Youssef", "Sophie", "Lucas",
            "Emma", "Mehdi", "Chloe", "Alex", "Sarah",
        ]
        last_names = [
            "Martin", "Dubois", "Benali", "Bernard", "Thomas",
            "Petit", "Alami", "Moreau", "Smith", "Rousseau",
        ]

        for idx in range(1, count + 1):
            fn = random.choice(first_names)
            ln = random.choice(last_names)
            cust_id = f"CUST-{idx:04d}"
            email = f"{fn.lower()}.{ln.lower()}{idx}@example.com"

            # 5% intentional email formatting anomaly
            if random.random() < 0.05:
                email = f"{fn.lower()}{ln.lower()}_invalid_email.com"

            days_ago = random.randint(10, 180)
            signup_date = (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()

            customers.append(
                {
                    "customer_id": cust_id,
                    "full_name": f"{fn} {ln}",
                    "email": email,
                    "country": random.choice(COUNTRIES),
                    "segment": random.choice(SEGMENTS),
                    "created_at": signup_date,
                }
            )
        return customers

    def generate_orders(
        self,
        products: List[Dict[str, Any]],
        customers: List[Dict[str, Any]],
        count: int = 500,
        anomaly_rate: float = 0.08,
    ) -> List[Dict[str, Any]]:
        """Generate order sales data with intentional anomalies (outliers, nulls, duplicates)."""
        orders = []
        now = datetime.now(timezone.utc)
        run_token = now.strftime("%H%M%S%f")

        for i in range(1, count + 1):
            order_id = f"ORD-{run_token}-{10000 + i}"
            customer = random.choice(customers)
            product = random.choice(products)
            qty = random.randint(1, 5)
            unit_price = product["price"]
            total_amt = round(qty * unit_price, 2)
            order_date = now - timedelta(
                days=random.randint(0, 30), minutes=random.randint(0, 1440)
            )

            order = {
                "order_id": order_id,
                "customer_id": customer["customer_id"],
                "product_id": product["product_id"],
                "quantity": qty,
                "unit_price": unit_price,
                "total_amount": total_amt,
                "payment_method": random.choice(PAYMENT_METHODS),
                "status": random.choice(ORDER_STATUSES),
                "order_timestamp": order_date.isoformat(),
            }

            # Inject controlled anomalies for quality checks & quarantine
            if random.random() < anomaly_rate:
                anomaly_type = random.choice(
                    ["negative_amount", "null_customer", "duplicate_id", "bad_timestamp"]
                )
                if anomaly_type == "negative_amount":
                    order["total_amount"] = -round(abs(total_amt), 2)
                elif anomaly_type == "null_customer":
                    order["customer_id"] = None
                elif anomaly_type == "duplicate_id" and orders:
                    order["order_id"] = orders[0]["order_id"]
                elif anomaly_type == "bad_timestamp":
                    order["order_timestamp"] = "INVALID_TIMESTAMP_STRING"

            orders.append(order)

        return orders

    def generate_web_events(
        self,
        customers: List[Dict[str, Any]],
        products: List[Dict[str, Any]],
        count: int = 1500,
    ) -> List[Dict[str, Any]]:
        """Generate web clickstream behavior logs (JSONL format)."""
        events = []
        now = datetime.now(timezone.utc)
        run_token = now.strftime("%H%M%S%f")

        for i in range(1, count + 1):
            cust = random.choice(customers) if random.random() > 0.15 else None
            prod = random.choice(products)
            event_type = random.choice(EVENT_TYPES)
            session_id = f"SESS-{random.randint(1000, 9999)}"
            ts = now - timedelta(days=random.randint(0, 30), minutes=random.randint(0, 1440))

            purchase_events = ["view_item", "add_to_cart", "purchase"]
            event = {
                "event_id": f"EVT-{run_token}-{100000 + i}",
                "session_id": session_id,
                "customer_id": cust["customer_id"] if cust else None,
                "event_type": event_type,
                "product_id": (
                    prod["product_id"] if event_type in purchase_events else None
                ),
                "url": f"https://shoppulse.store/{event_type}?prod={prod['product_id']}",
                "device": random.choice(["mobile", "desktop", "tablet"]),
                "timestamp": ts.isoformat(),
            }
            events.append(event)

        return events

    def generate_all(self, order_count: int = 500, event_count: int = 1500) -> Dict[str, Path]:
        """Generate and save all synthetic datasets into data/incoming."""
        timestamp_str = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")

        products = self.generate_products()
        customers = self.generate_customers(count=60)
        orders = self.generate_orders(products, customers, count=order_count)
        events = self.generate_web_events(customers, products, count=event_count)

        # File paths
        products_path = self.target_dir / "products.json"
        customers_path = self.target_dir / "customers.json"
        orders_path = self.target_dir / f"orders_{timestamp_str}.csv"
        events_path = self.target_dir / f"events_{timestamp_str}.jsonl"

        # Write Products JSON
        with open(products_path, "w", encoding="utf-8") as f:
            json.dump(products, f, indent=2)

        # Write Customers JSON
        with open(customers_path, "w", encoding="utf-8") as f:
            json.dump(customers, f, indent=2)

        # Write Orders CSV
        import pandas as pd

        df_orders = pd.DataFrame(orders)
        df_orders.to_csv(orders_path, index=False)

        # Write Web Events JSONL
        with open(events_path, "w", encoding="utf-8") as f:
            for evt in events:
                f.write(json.dumps(evt) + "\n")

        return {
            "products": products_path,
            "customers": customers_path,
            "orders": orders_path,
            "events": events_path,
        }
