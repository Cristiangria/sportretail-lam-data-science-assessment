# Wholesale Analytics | End-to-End Data & ML Case

An interview-ready analytical product that turns a local REST API into an auditable order-line master table, an executive BI story, and actionable customer segments.

## Start here

- Open `outputs/dashboard/executive_dashboard.html` for the self-contained bilingual executive dashboard.
- Open `outputs/pdf/business_one_pager.pdf` for the concise decision summary.
- Review `notebooks/01_etl.ipynb`, `notebooks/02_visualization.ipynb`, and `notebooks/03_model.ipynb` for the executed analytical workflow and evidence.
- Run `python run_all.py` to reproduce the pipeline and final artifacts.

## Executive answer

The 2024 data contain **$4.17M in gross order value**, but only **$1.85M is marked delivered**. A further **$1.79M remains confirmed or shipped**, while **$534K is cancelled**. This status-aware framing is the central analytical decision: demand, pipeline, and delivered performance should not be presented as the same kind of revenue.

Three commercial implications emerge:

1. Convert and age the open pipeline before interpreting demand as realized performance.
2. Protect footwear availability - it contributes approximately 49% of delivered value - while broadening baskets with adjacent categories.
3. Diagnose cancellation exposure in Chile and Peru before increasing demand-generation investment.

The clustering model adds three testable account strategies: **Growth Core**, **High-Value at Risk**, and **Category Entry**. K-Means with `k=2` is the statistical winner; a stable `k=3` operating view is retained because it separates two different commercial problems. The trade-off is explicit rather than hidden.

## Development flow

```text
Local REST API
    -> paginated HTTP extraction
    -> validation and row reconciliation
    -> order-line flattening and enrichment
    -> SQLite + Parquet + CSV master table
    -> executive dashboard and one-pager
    -> customer feature layer
    -> K-Means diagnostics and commercial segments
```

The code separates extraction, transformation, validation, persistence, dashboarding, and modeling. The notebooks explain decisions and display executed results; the reusable Python modules contain the production-style logic.

## Repository map

```text
api/                         Supplied local API and source assets
src/etl.py                   API extraction, cleaning, enrichment, persistence
src/dashboard_modern.py      Self-contained bilingual interactive HTML dashboard
src/segmentation.py          Customer feature engineering and clustering
notebooks/01_etl.ipynb       Executed ETL narrative and quality evidence
notebooks/02_visualization.ipynb  Executed five-chart business story
notebooks/03_model.ipynb     Executed EDA, model selection, profiles, limitations
data/processed/              Master table, audit, and segmentation outputs
outputs/dashboard/           Interactive executive dashboard
outputs/pdf/                 Business one-pager
tests/                       Automated transformation tests
run_all.py                   One-command analytical build
```

## Reproduce the solution

Tested with **Python 3.12.13**. Python 3.9+ is expected to work with compatible package versions.

### 1. Create an environment

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

macOS/Linux:

```bash
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Build everything

```bash
python run_all.py
```

This command starts the supplied API locally, waits for `/health`, extracts all records over HTTP, builds the analytical outputs, and shuts the API down.

### 3. Execute the notebooks

The submitted notebooks already include outputs. To regenerate them, keep the API running in one terminal:

```bash
cd api
python api_server.py
```

Then, from the repository root:

```bash
jupyter nbconvert --to notebook --execute notebooks/01_etl.ipynb --inplace
jupyter nbconvert --to notebook --execute notebooks/02_visualization.ipynb --inplace
jupyter nbconvert --to notebook --execute notebooks/03_model.ipynb --inplace
```

### 4. Run tests

```bash
pytest -q
```

## ETL decisions

### Grain and revenue

- The master-table grain is one row per order line.
- Required `revenue` is `unit_price x quantity` using the transactional order-line price.
- Catalog price is retained separately for reconciliation.
- `price_segment` follows the assessment thresholds: Economy `< $50`, Mid `$50-$200`, Premium `> $200`.

### Missing quantity

Twelve order lines have no quantity. They remain in the master table with `missing_quantity_flag=True`, `revenue_usable_flag=False`, and null `revenue`. They are excluded from value measures because imputing quantity would manufacture demand. Seven of the twelve belong to delivered orders, reinforcing the need to state metric coverage.

### Status-aware KPIs

| KPI | Definition | 2024 value |
|---|---|---:|
| Delivered value | Valid lines in delivered orders | $1.85M |
| Open pipeline | Valid lines in confirmed or shipped orders | $1.79M |
| Cancelled value | Valid lines in cancelled orders | $534K |
| Gross order value | Valid lines across every status | $4.17M |

“Delivered value” is a performance proxy, not accounting revenue: the data provide no invoicing, payment, return, tax, currency, or revenue-recognition fields.

## Explicit README-versus-data reconciliation

The supplied API README states that the dummy data contain “approximately three duplicated products.” The delivered API instance does **not** contain those duplicates.

The pipeline tests duplicates using:

- product ID;
- SKU;
- a commercial product key combining title, category, brand, price, and SKU;
- unique order IDs, user IDs, and order-line keys.

All duplicate counts are zero. The likely explanation is the generator's implementation: it appends copied products and then truncates the list back to the requested 120 records, so the appended copies do not survive in this generated instance. This is an inference from the supplied generator; the analytical decision relies on the observed API payload, not that inference.

**Decision:** report the contradiction and remove nothing. Deleting three arbitrary products would create data loss and could break order enrichment. The exact counts and rules are persisted in `data/processed/data_quality_report.json` and displayed in `notebooks/01_etl.ipynb`.

The generator also defines a `Team Sports` category, but the delivered catalog contains only Footwear, Apparel, Accessories, and Equipment. The same truncation behavior explains why the fifth category is not observed. Analyses use observed API categories and do not invent missing records.

## Dashboard reading order

1. KPI strip distinguishes delivered, pipeline, cancelled, and gross value.
2. Monthly status flow shows why gross demand should not be read as delivery.
3. Market-by-channel view locates delivered performance.
4. Category and price mix identifies portfolio concentration.
5. Retailer-type and cancellation views expose opportunity and risk.

Premium appears only in Footwear. This is supported by the delivered data, but it is primarily structural: Premium is defined as price above $200, while the observed maximum prices for Apparel, Equipment, and Accessories are below $130. It should be interpreted as a Footwear price tier, not evidence of a cross-category premium strategy.

Open `outputs/dashboard/executive_dashboard.html` in any modern browser. It is self-contained. The EN/ES selector translates the complete experience without resetting the active view. Visible controls filter market, channel, and multiple order statuses; a measure switch updates all charts between value, units, and orders; reset restores the complete view. Hover, zoom, and chart downloads remain available.

## Customer segmentation

### Feature layer

One row per customer with non-cancelled commercial activity:

- order count, total commercial value, average order value, and recency;
- units, category breadth, and channel breadth;
- footwear, premium, and e-commerce value shares;
- cancellation rate;
- country context.

Cancelled value is excluded from value features while cancellation rate is retained. Three active customers with no confirmed, shipped, or delivered activity are excluded from modeling and remain visible in the source master table.

### Algorithm and selection

K-Means was compared with Ward-linkage Agglomerative Clustering and diagonal-covariance Gaussian Mixtures. Skewed monetary, frequency, recency, and unit features are log transformed, then all behavioral features are robust-scaled. Country is deliberately excluded from distance calculations and retained for post-cluster profiling. Candidate values `k=2..6` use `random_state=42`; K-Means uses 50 initializations and is also checked across multiple seeds.

K-Means outperforms the tested Agglomerative and Gaussian Mixture alternatives. The strongest statistical solution is **K-Means, k=2, silhouette=0.377**. The selected operating view is **K-Means, k=3, silhouette=0.265**, with seed stability ARI of 1.000. It trades some compactness to isolate commercially distinct cancellation-risk and low-depth groups.

| Segment | Customers | Behavioral signature | Proposed action |
|---|---:|---|---|
| Growth Core | 54 | Broad, recent, low-cancellation multi-category behavior | Scale category expansion and digital reordering |
| High-Value at Risk | 16 | Material value and high AOV with elevated cancellation behavior | Recover fulfilment and confirmation leakage first |
| Category Entry | 12 | Low value, one-category depth, little digital or footwear participation | Qualify potential and test one adjacent-category offer |

Country is excluded from the clustering distance calculation so the algorithm does not produce geography-led “segments.” It remains available for profiling and activation after clusters are formed.

For the two-dimensional PCA visualization, the axes are named from their measured loadings: PCA 1 primarily represents purchase scale (value, units, and breadth), while PCA 2 primarily represents cancellation exposure and recency. PCA is only a visualization layer; clustering uses the complete transformed behavioral feature space.

## Limitations and next data

- Synthetic data are useful for evaluating workflow, not market truth.
- One year cannot establish seasonality, segment stability, or migration.
- No targets or comparable prior year are available.
- No margin, cost, tax, currency, return, inventory-history, service-level, credit, account-potential, or campaign-response fields are present.
- Clusters describe similarity; they do not predict treatment response or establish causality.

A production extension would add those fields, build cohort and target comparisons, test segment stability across time, and evaluate incremental campaign lift before operational rollout.
