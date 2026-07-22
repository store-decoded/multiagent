"""
Hand-curated table descriptions with enum values embedded.
In a real system, generate these once offline with an LLM over
information_schema + sampled distinct values.
"""

from dataclasses import dataclass
from typing import List

@dataclass
class TableDesc:
    name: str
    context: str  # rich, LLM-friendly description embedded into the retriever


# ---------- billing_db ----------
BILLING_TABLES: List[TableDesc] = [
    TableDesc(
        name="customers",
        context=(
            "Customer master data for Nimbus Retail.\n"
            "Columns:\n"
            "  id BIGINT PK — customer identifier.\n"
            "  email VARCHAR — contact email.\n"
            "  tier VARCHAR — customer tier. One of: 'free', 'premium', 'enterprise'.\n"
            "  region VARCHAR — ISO region. One of: 'NA-US', 'NA-CA', 'EU-DE', 'EU-FR', "
            "'EU-UK', 'APAC-JP', 'APAC-AU'.\n"
            "  created_at TIMESTAMP — signup time.\n"
            "  status VARCHAR — account status. One of: 'active', 'suspended', 'churned', 'trial'.\n"
            "Joins: id -> subscriptions.customer_id, invoices.customer_id, "
            "analytics_db.sessions.customer_id."
        ),
    ),
    TableDesc(
        name="subscriptions",
        context=(
            "Recurring subscription records. One row per subscription lifecycle.\n"
            "Columns:\n"
            "  id BIGINT PK.\n"
            "  customer_id BIGINT FK -> customers.id.\n"
            "  plan_code VARCHAR — plan identifier. One of: 'BASIC_M', 'BASIC_Y', "
            "'PRO_M', 'PRO_Y', 'ENT_CUSTOM'.\n"
            "  started_at TIMESTAMP.\n"
            "  ended_at TIMESTAMP NULL — null if still active.\n"
            "  mrr_cents INTEGER — monthly recurring revenue in cents."
        ),
    ),
    TableDesc(
        name="invoices",
        context=(
            "Invoices issued to customers.\n"
            "Columns:\n"
            "  id BIGINT PK.\n"
            "  customer_id BIGINT FK -> customers.id.\n"
            "  subscription_id BIGINT FK -> subscriptions.id.\n"
            "  issued_at TIMESTAMP.\n"
            "  due_at TIMESTAMP.\n"
            "  amount_cents INTEGER.\n"
            "  status VARCHAR — one of: 'draft', 'sent', 'paid', 'overdue', 'void'."
        ),
    ),
    TableDesc(
        name="payments",
        context=(
            "Payment attempts against invoices.\n"
            "Columns:\n"
            "  id BIGINT PK.\n"
            "  invoice_id BIGINT FK -> invoices.id.\n"
            "  paid_at TIMESTAMP.\n"
            "  method VARCHAR — one of: 'card', 'ach', 'wire', 'paypal'.\n"
            "  amount_cents INTEGER.\n"
            "  status VARCHAR — one of: 'pending', 'succeeded', 'failed', 'refunded'."
        ),
    ),
]

# ---------- inventory_db ----------
INVENTORY_TABLES: List[TableDesc] = [
    TableDesc(
        name="products",
        context=(
            "Product catalog. SKU is the natural primary key.\n"
            "Columns:\n"
            "  sku VARCHAR PK — stock keeping unit.\n"
            "  name VARCHAR.\n"
            "  category VARCHAR — one of: 'apparel', 'electronics', 'home', 'beauty', 'food'.\n"
            "  unit_price_cents INTEGER.\n"
            "  weight_grams INTEGER.\n"
            "  active BOOLEAN — whether currently sold."
        ),
    ),
    TableDesc(
        name="warehouses",
        context=(
            "Physical warehouses.\n"
            "Columns:\n"
            "  code VARCHAR PK — short code, e.g. 'WH-NA-1'.\n"
            "  name VARCHAR.\n"
            "  region VARCHAR — ISO region matching billing_db.customers.region. "
            "One of: 'NA-US', 'NA-CA', 'EU-DE', 'EU-FR', 'EU-UK', 'APAC-JP', 'APAC-AU'.\n"
            "  capacity_units INTEGER."
        ),
    ),
    TableDesc(
        name="stock_levels",
        context=(
            "Current stock per (sku, warehouse) pair.\n"
            "Columns:\n"
            "  sku VARCHAR FK -> products.sku.\n"
            "  warehouse_code VARCHAR FK -> warehouses.code.\n"
            "  on_hand INTEGER — units physically present.\n"
            "  reserved INTEGER — units allocated to open orders.\n"
            "  reorder_point INTEGER — trigger for restocking."
        ),
    ),
    TableDesc(
        name="suppliers",
        context=(
            "Suppliers who fulfill purchase orders.\n"
            "Columns:\n"
            "  id BIGINT PK.\n"
            "  name VARCHAR.\n"
            "  country VARCHAR — ISO country code, e.g. 'US', 'DE', 'CN', 'VN'.\n"
            "  lead_time_days INTEGER."
        ),
    ),
    TableDesc(
        name="purchase_orders",
        context=(
            "Purchase orders placed with suppliers.\n"
            "Columns:\n"
            "  id BIGINT PK.\n"
            "  supplier_id BIGINT FK -> suppliers.id.\n"
            "  warehouse_code VARCHAR FK -> warehouses.code.\n"
            "  sku VARCHAR FK -> products.sku.\n"
            "  qty INTEGER.\n"
            "  ordered_at TIMESTAMP.\n"
            "  received_at TIMESTAMP NULL.\n"
            "  status VARCHAR — one of: 'placed', 'in_transit', 'received', 'cancelled'."
        ),
    ),
]

# ---------- analytics_db ----------
ANALYTICS_TABLES: List[TableDesc] = [
    TableDesc(
        name="sessions",
        context=(
            "User web/app sessions. Joins to billing_db.customers by customer_id.\n"
            "Columns:\n"
            "  id UUID PK.\n"
            "  customer_id BIGINT — cross-DB FK to billing_db.customers.id "
            "(nullable for anonymous sessions).\n"
            "  started_at TIMESTAMP.\n"
            "  ended_at TIMESTAMP NULL.\n"
            "  device VARCHAR — one of: 'ios', 'android', 'web_desktop', 'web_mobile'.\n"
            "  country VARCHAR — ISO country code."
        ),
    ),
    TableDesc(
        name="events",
        context=(
            "Event stream from web/app. Each event ties to a session.\n"
            "Columns:\n"
            "  id BIGINT PK.\n"
            "  session_id UUID FK -> sessions.id.\n"
            "  event_type VARCHAR — one of: 'page_view', 'add_to_cart', 'checkout', "
            "'purchase', 'refund'.\n"
            "  occurred_at TIMESTAMP.\n"
            "  properties_jsonb JSONB — free-form payload. May contain 'sku' key "
            "referencing inventory_db.products.sku, 'amount_cents', 'page_path'."
        ),
    ),
    TableDesc(
        name="funnel_daily",
        context=(
            "Pre-aggregated daily funnel conversion metrics.\n"
            "Columns:\n"
            "  day DATE.\n"
            "  funnel_name VARCHAR — one of: 'signup', 'checkout', 'onboarding'.\n"
            "  step INTEGER — step number within the funnel, 1-based.\n"
            "  users INTEGER — unique users entering this step.\n"
            "  conversion_rate NUMERIC — fraction reaching the next step, 0..1."
        ),
    ),
]

# Per-DB descriptions for the router
DB_DESCRIPTIONS = {
    "billing": (
        "Billing database. Contains customer accounts, recurring subscriptions, "
        "invoices, and payment records. Use for questions about revenue, MRR, "
        "customer tiers, churn, invoice status, and payment methods."
    ),
    "inventory": (
        "Inventory database. Contains product catalog, warehouses, stock levels, "
        "suppliers, and purchase orders. Use for questions about SKUs, stock "
        "availability, reorder points, supplier lead times, and warehouse capacity."
    ),
    "analytics": (
        "Analytics database. Contains session and event data plus pre-aggregated "
        "funnel metrics. Use for questions about user behavior, device mix, "
        "conversion funnels, page views, and event-level activity."
    ),
}