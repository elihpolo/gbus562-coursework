"""The BusinessIQ AI business data schema.

One row = one reporting period for one entity (a store, practice area, department, location, or the whole
business). Only `period` and at least one numeric field are required; every other field is optional, and a
metric is calculated only when all of its inputs are present. Nothing is ever filled in or estimated.

Money fields (revenue, expenses, cogs, labor_cost and the budgets) may be negative, because refunds, credits
and adjustments are legitimate; negative money is used as given and reported as a warning so a person can
confirm it. Counts, hours and capacity (units_output, labor_hours, headcount, customers, capacity) cannot be
negative: a negative value there is invalid and treated as missing.
Column names are matched case-insensitively with common aliases (see ALIASES), so "Sales", "Net Sales"
and "revenue" all map to `revenue`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Field:
    name: str
    description: str
    required: bool = False
    numeric: bool = True
    allow_negative: bool = False       # True for money fields: refunds, credits and adjustments can be negative
    aliases: tuple[str, ...] = ()


FIELDS: tuple[Field, ...] = (
    Field("period", "Reporting period: 2026-03, Mar 2026, 2026-Q1, 2026 (annual) or a date", required=True,
          numeric=False, aliases=("month", "date", "reporting_period", "year_month", "quarter")),
    Field("entity", "Store, practice area, department or location (optional; default 'All')", numeric=False,
          aliases=("location", "store", "department", "segment", "business_unit", "practice", "site", "branch")),
    Field("revenue", "Revenue in dollars", allow_negative=True, aliases=("sales", "total_revenue", "net_sales")),
    Field("expenses", "Total operating expenses in dollars (including cogs and labor_cost)",
          allow_negative=True, aliases=("operating_expenses", "total_expenses", "opex", "total_costs")),
    Field("cogs", "Cost of goods sold in dollars", allow_negative=True, aliases=("cost_of_goods_sold", "cost_of_sales")),
    Field("labor_cost", "Labor cost in dollars", allow_negative=True, aliases=("labor_costs", "payroll", "labor", "wages")),
    Field("budget_revenue", "Budgeted revenue", allow_negative=True, aliases=("revenue_budget", "planned_revenue")),
    Field("budget_expenses", "Budgeted operating expenses", allow_negative=True,
          aliases=("expense_budget", "expenses_budget", "planned_expenses", "budget_opex")),
    Field("units_output", "Units produced or sold",
          aliases=("units", "output", "units_produced", "units_sold")),
    Field("labor_hours", "Labor hours worked", aliases=("hours", "hours_worked")),
    Field("headcount", "Number of employees (FTE)", aliases=("employees", "fte", "staff")),
    Field("customers", "Customers, transactions, orders, visits or attendance",
          aliases=("transactions", "orders", "visits", "visitors", "attendance", "guests")),
    Field("capacity", "Capacity available for customers (for example daily visitor capacity x days open)",
          aliases=("available_capacity", "capacity_units")),
)

FIELD_BY_NAME = {f.name: f for f in FIELDS}
NUMERIC_FIELDS = tuple(f.name for f in FIELDS if f.numeric)
MONEY_FIELDS = tuple(f.name for f in FIELDS if f.numeric and f.allow_negative)
TEXT_FIELDS = tuple(f.name for f in FIELDS if not f.numeric)
DEFAULT_ENTITY = "All"

ALIASES: dict[str, str] = {}
for _f in FIELDS:
    for _a in (_f.name, *_f.aliases):
        ALIASES[_a] = _f.name


def normalize_header(header: object) -> str:
    """'Net Sales ($)' -> 'net_sales'."""
    return re.sub(r"[^a-z0-9]+", "_", str(header).strip().lower()).strip("_")


def schema_description() -> str:
    lines = []
    for f in FIELDS:
        tag = "required" if f.required else "optional"
        lines.append(f"  {f.name:<16} {tag:<9} {f.description}")
    return "\n".join(lines)
