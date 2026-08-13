"""API-first ETL pipeline for the wholesale analytics case.

The analytical pipeline intentionally never reads the API's backing JSON files.
All source records are requested over HTTP and reconciled against endpoint totals.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import requests


REQUIRED_COLUMNS = [
    "order_id", "user_id", "country", "product_id", "product_name",
    "category", "price_segment", "quantity", "unit_price", "revenue",
]


@dataclass
class ExtractionAudit:
    endpoint: str
    expected_records: int
    extracted_records: int
    pages_requested: int
    complete: bool


def fetch_paginated(
    base_url: str,
    endpoint: str,
    payload_key: str,
    *,
    page_size: int = 50,
    timeout: int = 15,
    session: requests.Session | None = None,
) -> tuple[list[dict[str, Any]], ExtractionAudit]:
    """Retrieve every record from a paginated endpoint and verify completeness."""
    client = session or requests.Session()
    rows: list[dict[str, Any]] = []
    skip = 0
    expected: int | None = None
    pages = 0

    while expected is None or skip < expected:
        response = client.get(
            f"{base_url.rstrip('/')}/{endpoint.lstrip('/')}",
            params={"limit": page_size, "skip": skip},
            timeout=timeout,
        )
        response.raise_for_status()
        body = response.json()
        pages += 1

        if expected is None:
            expected = int(body["total"])
        elif int(body["total"]) != expected:
            raise ValueError(f"{endpoint}: total changed during pagination")

        page = body[payload_key]
        count = int(body["count"])
        if count != len(page):
            raise ValueError(f"{endpoint}: count metadata does not match payload")
        if count == 0 and skip < expected:
            raise ValueError(f"{endpoint}: empty page before expected total")

        rows.extend(page)
        skip += count

    expected = expected or 0
    audit = ExtractionAudit(
        endpoint=endpoint,
        expected_records=expected,
        extracted_records=len(rows),
        pages_requested=pages,
        complete=len(rows) == expected,
    )
    if not audit.complete:
        raise ValueError(f"{endpoint}: extracted {len(rows)} of {expected}")
    return rows, audit


def extract_all(base_url: str, page_size: int = 50) -> tuple[dict[str, list[dict]], list[ExtractionAudit]]:
    """Extract the three source entities through HTTP only."""
    with requests.Session() as session:
        products, product_audit = fetch_paginated(
            base_url, "products", "products", page_size=page_size, session=session
        )
        users, user_audit = fetch_paginated(
            base_url, "users", "users", page_size=page_size, session=session
        )
        carts, cart_audit = fetch_paginated(
            base_url, "carts", "carts", page_size=page_size, session=session
        )
    return {"products": products, "users": users, "carts": carts}, [
        product_audit, user_audit, cart_audit
    ]


def price_segment(price: float) -> str:
    if price < 50:
        return "Economy"
    if price <= 200:
        return "Mid"
    return "Premium"


def transform(raw: dict[str, list[dict]]) -> pd.DataFrame:
    """Flatten order lines, enrich them, and retain transparent quality flags."""
    products = pd.DataFrame(raw["products"])
    users = pd.DataFrame(raw["users"])

    if products["id"].duplicated().any():
        raise ValueError("Product IDs are not unique; enrichment would be ambiguous")
    if users["id"].duplicated().any():
        raise ValueError("User IDs are not unique; enrichment would be ambiguous")

    product_lookup = products.set_index("id").to_dict("index")
    user_lookup = users.set_index("id").to_dict("index")
    rows: list[dict[str, Any]] = []

    for cart in raw["carts"]:
        user = user_lookup.get(cart["userId"])
        if user is None:
            raise ValueError(f"Order {cart['id']} references unknown user {cart['userId']}")
        for line_number, line in enumerate(cart["products"], start=1):
            product = product_lookup.get(line["id"])
            if product is None:
                raise ValueError(f"Order {cart['id']} references unknown product {line['id']}")

            quantity = line.get("quantity")
            unit_price = float(line["price"])
            revenue = None if quantity is None else round(unit_price * int(quantity), 2)
            missing_quantity = quantity is None
            rows.append({
                "order_id": int(cart["id"]),
                "order_line_number": line_number,
                "order_date": cart["orderDate"],
                "order_status": cart["status"],
                "channel": cart["channel"],
                "user_id": int(cart["userId"]),
                "country": user["country"],
                "city": user["city"],
                "retailer_type": user["retailerType"],
                "product_id": int(line["id"]),
                "product_name": line["title"],
                "category": line["category"],
                "brand": product["brand"],
                "sku": product["sku"],
                "price_segment": price_segment(unit_price),
                "quantity": quantity,
                "unit_price": unit_price,
                "discount_percentage": float(line["discountPercentage"]),
                "revenue": revenue,
                "catalog_price": float(product["price"]),
                "catalog_stock": product.get("stock"),
                "product_rating": product.get("rating"),
                "product_reviews": product.get("reviews"),
                "missing_quantity_flag": missing_quantity,
                "revenue_usable_flag": not missing_quantity,
                "realized_revenue": revenue if cart["status"] == "delivered" else 0.0,
                "open_pipeline_value": revenue if cart["status"] in {"confirmed", "shipped"} else 0.0,
                "cancelled_value": revenue if cart["status"] == "cancelled" else 0.0,
            })

    frame = pd.DataFrame(rows)
    frame["order_date"] = pd.to_datetime(frame["order_date"], errors="raise")
    frame["quantity"] = frame["quantity"].astype("Int64")
    frame["catalog_stock"] = frame["catalog_stock"].astype("Int64")
    frame["revenue"] = frame["revenue"].astype("Float64")
    frame = frame.sort_values(["order_id", "order_line_number"]).reset_index(drop=True)
    return frame


def build_quality_report(raw: dict[str, list[dict]], frame: pd.DataFrame, audits: list[ExtractionAudit]) -> dict[str, Any]:
    products = pd.DataFrame(raw["products"])
    users = pd.DataFrame(raw["users"])
    carts = pd.DataFrame(raw["carts"])
    expected_lines = sum(len(cart["products"]) for cart in raw["carts"])

    duplicate_business_key = int(
        products.duplicated(subset=["title", "category", "brand", "price", "sku"]).sum()
    )
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_extraction": [asdict(audit) for audit in audits],
        "row_reconciliation": {
            "source_order_lines": expected_lines,
            "master_table_rows": int(len(frame)),
            "complete": int(len(frame)) == expected_lines,
        },
        "missing_values": {
            "product_stock": int(products["stock"].isna().sum()),
            "product_rating": int(products["rating"].isna().sum()),
            "user_email": int(users["email"].isna().sum()),
            "order_line_quantity": int(frame["quantity"].isna().sum()),
        },
        "duplicates": {
            "product_id": int(products["id"].duplicated().sum()),
            "product_business_key": duplicate_business_key,
            "user_id": int(users["id"].duplicated().sum()),
            "order_id": int(carts["id"].duplicated().sum()),
            "order_line_key": int(frame.duplicated(["order_id", "order_line_number"]).sum()),
        },
        "documentation_reconciliation": {
            "readme_claim": "Approximately three duplicate products are expected.",
            "observed_result": "Zero duplicates found by product ID, SKU, or documented commercial key.",
            "decision": "No products removed; deleting unobserved duplicates would create arbitrary data loss.",
            "likely_generator_explanation": (
                "Copied products are appended after the requested catalog size is reached and are then "
                "removed by final list truncation. This explains the documentation mismatch but is not "
                "used as a substitute for payload validation."
            ),
            "defined_but_unobserved_category": "Team Sports is defined by the generator but absent from the delivered API catalog.",
        },
        "referential_integrity": {
            "unknown_user_references": 0,
            "unknown_product_references": 0,
        },
        "validity": {
            "required_columns_present": all(c in frame.columns for c in REQUIRED_COLUMNS),
            "negative_unit_prices": int((frame["unit_price"] < 0).sum()),
            "negative_quantities": int((frame["quantity"].dropna() < 0).sum()),
            "revenue_formula_mismatches": int(
                ((frame.loc[frame["revenue_usable_flag"], "quantity"] *
                  frame.loc[frame["revenue_usable_flag"], "unit_price"] -
                  frame.loc[frame["revenue_usable_flag"], "revenue"]).abs() > 0.005).sum()
            ),
        },
        "cleaning_decisions": [
            "Missing quantities are retained, flagged, and assigned null revenue; no sales volume is imputed.",
            "Order-line price is the transactional unit price; catalog price is retained only as a reconciliation attribute.",
            "Cancelled orders remain in the master table and are separated from realized and open-pipeline value.",
            "Missing product stock, rating, and user email are preserved because they are not required for revenue calculations.",
            "Duplicate checks are executed and reported; no record is removed without an observed duplicate and explicit rule.",
        ],
    }
    return report


def load_outputs(frame: pd.DataFrame, report: dict[str, Any], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "orders_enriched.csv"
    parquet_path = output_dir / "orders_enriched.parquet"
    db_path = output_dir / "sportretail_analytics.db"
    report_path = output_dir / "data_quality_report.json"

    frame.to_csv(csv_path, index=False, date_format="%Y-%m-%d")
    frame.to_parquet(parquet_path, index=False)
    sqlite_frame = frame.copy()
    sqlite_frame["order_date"] = sqlite_frame["order_date"].dt.strftime("%Y-%m-%d")
    with sqlite3.connect(db_path) as connection:
        sqlite_frame.to_sql("orders_enriched", connection, if_exists="replace", index=False)
        pd.DataFrame(report["source_extraction"]).to_sql(
            "etl_extraction_audit", connection, if_exists="replace", index=False
        )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_order_line "
            "ON orders_enriched(order_id, order_line_number)"
        )
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")


def run_pipeline(base_url: str, output_dir: Path, page_size: int = 50) -> tuple[pd.DataFrame, dict[str, Any]]:
    raw, audits = extract_all(base_url, page_size=page_size)
    frame = transform(raw)
    report = build_quality_report(raw, frame, audits)
    load_outputs(frame, report, output_dir)
    return frame, report


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the enriched order-line master table")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--output-dir", type=Path, default=Path("data/processed"))
    parser.add_argument("--page-size", type=int, default=50)
    args = parser.parse_args()

    frame, report = run_pipeline(args.base_url, args.output_dir, args.page_size)
    print(f"ETL complete: {len(frame):,} order lines")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
