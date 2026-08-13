"""Behavior-led customer segmentation with algorithm comparison and business trade-offs."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.cluster import AgglomerativeClustering, KMeans
from sklearn.decomposition import PCA
from sklearn.metrics import (
    adjusted_rand_score,
    calinski_harabasz_score,
    davies_bouldin_score,
    silhouette_score,
)
from sklearn.mixture import GaussianMixture
from sklearn.preprocessing import RobustScaler


COMMERCIAL_STATUSES = {"confirmed", "shipped", "delivered"}
MODEL_FEATURES = [
    "order_count", "total_value", "average_order_value", "recency_days",
    "total_units", "category_breadth", "channel_breadth", "footwear_share",
    "premium_share", "ecommerce_share", "cancellation_rate",
]
LOG_FEATURES = [
    "order_count", "total_value", "average_order_value", "recency_days", "total_units",
]


def build_customer_features(lines: pd.DataFrame) -> pd.DataFrame:
    """Create one row per commercially active customer."""
    usable = lines[lines["revenue_usable_flag"]].copy()
    commercial = usable[usable["order_status"].isin(COMMERCIAL_STATUSES)].copy()
    all_orders = lines[["user_id", "order_id", "order_status"]].drop_duplicates()

    order_values = commercial.groupby(["user_id", "order_id"], as_index=False).agg(
        order_value=("revenue", "sum"), order_date=("order_date", "max")
    )
    base = order_values.groupby("user_id").agg(
        order_count=("order_id", "nunique"), total_value=("order_value", "sum"),
        average_order_value=("order_value", "mean"), last_order_date=("order_date", "max"),
    )
    base["recency_days"] = (pd.Timestamp("2025-01-01") - base["last_order_date"]).dt.days

    behavior = commercial.groupby("user_id").agg(
        total_units=("quantity", "sum"), category_breadth=("category", "nunique"),
        channel_breadth=("channel", "nunique"),
    )
    shares = commercial.assign(
        footwear_value=np.where(commercial["category"].eq("Footwear"), commercial["revenue"], 0),
        premium_value=np.where(commercial["price_segment"].eq("Premium"), commercial["revenue"], 0),
        ecommerce_value=np.where(commercial["channel"].eq("E-commerce B2B"), commercial["revenue"], 0),
    ).groupby("user_id").agg(
        footwear_value=("footwear_value", "sum"), premium_value=("premium_value", "sum"),
        ecommerce_value=("ecommerce_value", "sum"),
    )
    statuses = all_orders.groupby("user_id").agg(
        all_order_count=("order_id", "nunique"),
        cancelled_order_count=("order_status", lambda s: int(s.eq("cancelled").sum())),
    )
    context = lines.groupby("user_id").agg(
        country=("country", "first"), retailer_type=("retailer_type", "first")
    )

    features = base.join([behavior, shares, statuses, context])
    features["footwear_share"] = features["footwear_value"] / features["total_value"]
    features["premium_share"] = features["premium_value"] / features["total_value"]
    features["ecommerce_share"] = features["ecommerce_value"] / features["total_value"]
    features["cancellation_rate"] = features["cancelled_order_count"] / features["all_order_count"]
    return features.reset_index()


def prepare_model_matrix(features: pd.DataFrame) -> tuple[np.ndarray, RobustScaler]:
    """Reduce skew and outlier sensitivity before distance-based clustering."""
    model_frame = features[MODEL_FEATURES].copy()
    for column in LOG_FEATURES:
        model_frame[column] = np.log1p(model_frame[column])
    scaler = RobustScaler()
    return scaler.fit_transform(model_frame), scaler


def compare_models(matrix: np.ndarray) -> pd.DataFrame:
    rows = []
    for k in range(2, 7):
        candidates = {
            "K-Means": KMeans(n_clusters=k, random_state=42, n_init=50),
            "Agglomerative": AgglomerativeClustering(n_clusters=k, linkage="ward"),
            "Gaussian Mixture": GaussianMixture(
                n_components=k, random_state=42, n_init=10, covariance_type="diag"
            ),
        }
        for algorithm, model in candidates.items():
            labels = model.fit_predict(matrix)
            rows.append({
                "algorithm": algorithm, "k": k,
                "silhouette": silhouette_score(matrix, labels),
                "davies_bouldin": davies_bouldin_score(matrix, labels),
                "calinski_harabasz": calinski_harabasz_score(matrix, labels),
                "smallest_segment": int(pd.Series(labels).value_counts().min()),
            })
    return pd.DataFrame(rows).sort_values(
        ["silhouette", "davies_bouldin"], ascending=[False, True]
    ).reset_index(drop=True)


def kmeans_seed_stability(matrix: np.ndarray, k: int) -> float:
    reference = KMeans(n_clusters=k, random_state=42, n_init=50).fit_predict(matrix)
    scores = []
    for seed in [7, 21, 42, 84, 168]:
        labels = KMeans(n_clusters=k, random_state=seed, n_init=50).fit_predict(matrix)
        scores.append(adjusted_rand_score(reference, labels))
    return float(np.mean(scores))


def fit_segmentation(
    features: pd.DataFrame,
    output_dir: Path,
    *,
    total_active_customers: int | None = None,
) -> tuple[pd.DataFrame, dict]:
    output_dir.mkdir(parents=True, exist_ok=True)
    matrix, _ = prepare_model_matrix(features)
    comparison = compare_models(matrix)

    # k=2 is statistically strongest. k=3 is the operating view because it separates
    # a high-cancellation/high-value group from low-depth category-entry accounts.
    selected_k = 3
    model = KMeans(n_clusters=selected_k, random_state=42, n_init=50)
    result = features.copy()
    result["cluster_id"] = model.fit_predict(matrix)

    profile = result.groupby("cluster_id").agg(
        customers=("user_id", "count"), median_total_value=("total_value", "median"),
        median_orders=("order_count", "median"), median_aov=("average_order_value", "median"),
        median_recency=("recency_days", "median"), median_cancel_rate=("cancellation_rate", "median"),
        median_category_breadth=("category_breadth", "median"),
        median_ecommerce_share=("ecommerce_share", "median"),
        median_footwear_share=("footwear_share", "median"),
    ).reset_index()

    cancellation_cluster = int(profile.set_index("cluster_id")["median_cancel_rate"].idxmax())
    remaining = profile[profile.cluster_id.ne(cancellation_cluster)].set_index("cluster_id")
    development_cluster = int(remaining["median_total_value"].idxmin())
    core_cluster = int(next(iter(set(profile.cluster_id) - {cancellation_cluster, development_cluster})))
    names = {
        core_cluster: "Growth Core",
        cancellation_cluster: "High-Value at Risk",
        development_cluster: "Category Entry",
    }
    actions = {
        "Growth Core": "Scale category expansion and digital reordering; monitor breadth and repeat frequency.",
        "High-Value at Risk": "Resolve cancellation and fulfilment friction before acquisition spend; monitor saved value.",
        "Category Entry": "Qualify potential and test one adjacent-category offer; monitor second-order conversion.",
    }
    result["segment"] = result["cluster_id"].map(names)
    profile["segment"] = profile["cluster_id"].map(names)
    profile["recommended_action"] = profile["segment"].map(actions)

    pca = PCA(n_components=2, random_state=42)
    coords = pca.fit_transform(matrix)
    result["pca_1"], result["pca_2"] = coords[:, 0], coords[:, 1]

    k2 = comparison[(comparison.algorithm.eq("K-Means")) & (comparison.k.eq(2))].iloc[0]
    k3 = comparison[(comparison.algorithm.eq("K-Means")) & (comparison.k.eq(3))].iloc[0]
    summary = {
        "statistical_winner": "K-Means, k=2",
        "operating_model": "K-Means, k=3",
        "tradeoff": (
            f"k=2 has stronger separation (silhouette {k2.silhouette:.3f}); k=3 scores "
            f"{k3.silhouette:.3f} but isolates a commercially distinct cancellation-risk group "
            "and a low-depth category-entry group. Both views are reported."
        ),
        "k3_seed_stability_ari": kmeans_seed_stability(matrix, 3),
        "customers_modeled": int(len(result)),
        "customers_excluded_no_commercial_activity": int(
            (total_active_customers if total_active_customers is not None else len(result)) - len(result)
        ),
        "random_state": 42,
        "country_handling": (
            "Country is excluded from distance calculations to prevent geography-led clusters; "
            "it is retained for post-cluster profiling and activation."
        ),
        "limitations": [
            "Synthetic one-year data cannot establish stable real-world behavior or segment migration.",
            "The operating k=3 view deliberately trades some compactness for commercial actionability.",
            "Clusters describe similarity; they do not predict response or prove causality.",
            "Margin, service level, credit, account potential, and campaign response are absent.",
        ],
    }

    result.to_csv(output_dir / "customer_segments.csv", index=False)
    profile.to_csv(output_dir / "segment_profiles.csv", index=False)
    comparison.to_csv(output_dir / "model_comparison.csv", index=False)
    comparison[comparison.algorithm.eq("K-Means")].to_csv(
        output_dir / "cluster_diagnostics.csv", index=False
    )
    (output_dir / "segmentation_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    return result, {"summary": summary, "profile": profile, "comparison": comparison}


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    lines = pd.read_parquet(root / "data" / "processed" / "orders_enriched.parquet")
    features = build_customer_features(lines)
    _, artifacts = fit_segmentation(
        features, root / "data" / "processed",
        total_active_customers=int(lines["user_id"].nunique()),
    )
    print(json.dumps(artifacts["summary"], indent=2))
    print(artifacts["profile"].to_string(index=False))


if __name__ == "__main__":
    main()
