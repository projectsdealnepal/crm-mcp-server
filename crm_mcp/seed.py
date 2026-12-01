"""Deterministic sample data, so every demo run looks the same.

Usage: python -m crm_mcp.seed [--reset]
"""

from __future__ import annotations

import argparse
import random
from datetime import datetime, timedelta, timezone

from .config import Settings
from .db import connect

FIRST = ["Olivia", "Liam", "Emma", "Noah", "Ava", "Elijah", "Sophia", "James", "Mia", "Lucas",
         "Amelia", "Mason", "Harper", "Ethan", "Ella", "Aarav", "Priya", "Kenji", "Lena", "Mateo",
         "Chloe", "Omar", "Sara", "Jonas", "Ines", "Diego", "Freya", "Hugo", "Nora", "Ravi"]
LAST = ["Smith", "Johnson", "Brown", "Garcia", "Miller", "Davis", "Lopez", "Wilson", "Taylor",
        "Moore", "Sharma", "Tanaka", "Muller", "Rossi", "Silva", "Nguyen", "Kim", "Dubois",
        "Novak", "Larsen"]
COMPANY_A = ["North", "Blue", "Bright", "Summit", "Atlas", "Cedar", "Harbor", "Nova", "Pine",
             "Vertex", "Granite", "Silver", "Lumen", "Orbit", "Maple"]
COMPANY_B = ["Analytics", "Logistics", "Dental", "Labs", "Retail", "Studio", "Health", "Foods",
             "Solar", "Legal", "Realty", "Fitness", "Media", "Software", "Travel"]
COUNTRIES = ["United States", "United Kingdom", "Germany", "Canada", "Australia", "Netherlands",
             "India", "Japan", "France", "Brazil"]
PRODUCTS = {"Starter plan": 49, "Growth plan": 199, "Scale plan": 899, "Onboarding package": 1500,
            "Add-on: Analytics": 99, "Add-on: API access": 149}
NOTE_TEMPLATES = [
    "Asked about pricing for the {p}.",
    "Mentioned budget review next quarter.",
    "Happy with support response time.",
    "Reported a bug in CSV export; resolved.",
    "Interested in upgrading to the {p}.",
    "Champion changed roles; new contact needed.",
]

# Dates are relative to today, so "inactive for 60 days" stays meaningful whenever you run the demo.
NOW = datetime.now(timezone.utc).replace(hour=9, minute=0, second=0, microsecond=0)


def _iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat()


def seed(settings: Settings, reset: bool = False, n_customers: int = 60) -> dict[str, int]:
    conn = connect(settings.db_path)
    if reset:
        for table in ("tasks", "notes", "orders", "customers"):
            conn.execute(f"DELETE FROM {table}")
    if conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0]:
        return {"customers": conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0], "seeded": 0}

    rng = random.Random(42)
    used_emails: set[str] = set()
    counts = {"customers": 0, "orders": 0, "notes": 0, "tasks": 0}
    for cid in range(1, n_customers + 1):
        first, last = rng.choice(FIRST), rng.choice(LAST)
        company = f"{rng.choice(COMPANY_A)} {rng.choice(COMPANY_B)}"
        domain = company.lower().replace(" ", "") + ".example"
        email = f"{first.lower()}.{last.lower()}@{domain}"
        while email in used_emails:
            email = f"{first.lower()}.{last.lower()}{rng.randint(2, 99)}@{domain}"
        used_emails.add(email)
        segment = rng.choices(["SMB", "Mid-Market", "Enterprise"], weights=[6, 3, 1])[0]
        created = NOW - timedelta(days=rng.randint(120, 900))

        # How recently this customer last bought decides their status.
        profile = rng.choices(["active", "cooling", "inactive", "lead"], weights=[5, 2, 2, 1])[0]
        status = {"active": "active", "cooling": "at_risk", "inactive": "churned", "lead": "lead"}[profile]
        conn.execute(
            "INSERT INTO customers VALUES (?,?,?,?,?,?,?,?)",
            (cid, f"{first} {last}", company, email, rng.choice(COUNTRIES), segment, status, _iso(created)),
        )
        counts["customers"] += 1

        if profile != "lead":
            last_order_days_ago = {"active": rng.randint(1, 30), "cooling": rng.randint(45, 90),
                                   "inactive": rng.randint(120, 300)}[profile]
            n_orders = rng.randint(2, 9) * (2 if segment == "Enterprise" else 1)
            span = max(1, (NOW - created).days - last_order_days_ago)
            for i in range(n_orders):
                days_ago = last_order_days_ago if i == 0 else last_order_days_ago + rng.randint(1, span)
                product = rng.choice(list(PRODUCTS))
                mult = {"SMB": 1, "Mid-Market": 3, "Enterprise": 10}[segment]
                amount = round(PRODUCTS[product] * mult * rng.uniform(0.9, 1.1), 2)
                conn.execute(
                    "INSERT INTO orders (customer_id, product, amount, ordered_at) VALUES (?,?,?,?)",
                    (cid, product, amount, _iso(NOW - timedelta(days=days_ago))),
                )
                counts["orders"] += 1

        for _ in range(rng.randint(0, 3)):
            body = rng.choice(NOTE_TEMPLATES).format(p=rng.choice(list(PRODUCTS)))
            conn.execute(
                "INSERT INTO notes (customer_id, body, author, created_at) VALUES (?,?,?,?)",
                (cid, body, rng.choice(["sales", "support", "success"]),
                 _iso(NOW - timedelta(days=rng.randint(1, 200)))),
            )
            counts["notes"] += 1

        if rng.random() < 0.2:
            conn.execute(
                "INSERT INTO tasks (customer_id, title, due_date, created_at) VALUES (?,?,?,?)",
                (cid, "Quarterly check-in call", (NOW + timedelta(days=rng.randint(1, 30))).date().isoformat(),
                 _iso(NOW - timedelta(days=rng.randint(1, 10)))),
            )
            counts["tasks"] += 1

    conn.commit()
    counts["seeded"] = 1
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Load demo CRM data")
    parser.add_argument("--reset", action="store_true", help="delete existing rows first")
    args = parser.parse_args()
    print(seed(Settings.from_env(), reset=args.reset))


if __name__ == "__main__":
    main()
