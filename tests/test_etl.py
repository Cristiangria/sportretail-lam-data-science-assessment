import pandas as pd

from src.etl import price_segment, transform
from src.segmentation import build_customer_features


def test_price_segment_boundaries():
    assert price_segment(49.99) == "Economy"
    assert price_segment(50.00) == "Mid"
    assert price_segment(200.00) == "Mid"
    assert price_segment(200.01) == "Premium"


def test_missing_quantity_is_preserved_and_flagged():
    raw = {
        "products": [{
            "id": 7, "title": "Test Shoe", "category": "Footwear", "brand": "Test",
            "price": 80.0, "discountPercentage": 5.0, "stock": None, "rating": None,
            "reviews": 10, "sku": "T-7",
        }],
        "users": [{
            "id": 3, "country": "Chile", "city": "Santiago",
            "retailerType": "Independent", "email": None,
        }],
        "carts": [{
            "id": 1, "userId": 3, "orderDate": "2024-01-01", "status": "confirmed",
            "channel": "Direct Sales", "products": [{
                "id": 7, "title": "Test Shoe", "price": 80.0, "quantity": None,
                "category": "Footwear", "discountPercentage": 5.0,
            }],
        }],
    }
    frame = transform(raw)
    assert len(frame) == 1
    assert pd.isna(frame.loc[0, "quantity"])
    assert pd.isna(frame.loc[0, "revenue"])
    assert bool(frame.loc[0, "missing_quantity_flag"])
    assert not bool(frame.loc[0, "revenue_usable_flag"])


def test_cancelled_value_does_not_inflate_customer_value():
    raw = {
        "products": [{"id": 1, "title": "Item", "category": "Equipment", "brand": "B", "price": 100.0, "discountPercentage": 0.0, "stock": 2, "rating": 4.0, "reviews": 1, "sku": "S1"}],
        "users": [{"id": 1, "country": "Perú", "city": "Lima", "retailerType": "Independent", "email": "a@b.co"}],
        "carts": [
            {"id": 1, "userId": 1, "orderDate": "2024-01-01", "status": "delivered", "channel": "Direct Sales", "products": [{"id": 1, "title": "Item", "price": 100.0, "quantity": 2, "category": "Equipment", "discountPercentage": 0.0}]},
            {"id": 2, "userId": 1, "orderDate": "2024-02-01", "status": "cancelled", "channel": "Direct Sales", "products": [{"id": 1, "title": "Item", "price": 100.0, "quantity": 9, "category": "Equipment", "discountPercentage": 0.0}]},
        ],
    }
    feature = build_customer_features(transform(raw)).iloc[0]
    assert feature["total_value"] == 200.0
    assert feature["cancellation_rate"] == 0.5
