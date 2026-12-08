"""Generates the three FICTIONAL sample datasets in this folder (seeded, so the output is reproducible).

    .venv\\Scripts\\python.exe capstone\\sample-data\\generate_samples.py

  retail-harborview.csv                    Harborview Outfitters (fictional retailer, 2 stores)
  professional-services-lindqvist.csv      Lindqvist & Moreau Consulting (fictional firm, 2 practice areas)
  recreation-pinecrest.xlsx                Pinecrest Adventure Park (fictional recreation operator, 2 sites)

All companies, people and numbers are invented. A few optional cells are deliberately left blank (for
example headcount at one site) so the validation and "not calculable" behavior can be demonstrated.
Existing files are overwritten, so only re-run this to regenerate the samples.
"""

from __future__ import annotations

import random
from pathlib import Path

import pandas as pd

OUT = Path(__file__).resolve().parent
RNG = random.Random(562)
MONTHS = [f"2025-{m:02d}" for m in range(1, 13)]
DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


def jitter(value: float, pct: float = 0.02) -> float:
    return value * (1 + RNG.uniform(-pct, pct))


def retail() -> pd.DataFrame:
    season = [0.85, 0.80, 0.90, 0.95, 1.00, 1.00, 1.05, 1.05, 0.95, 1.00, 1.25, 1.50]
    stores = {   # base monthly revenue, base labor hours, wage, fixed overhead, headcount, overtime creep per month
        "Downtown": (210000, 1650, 21.5, 28000, 24, 0.0),
        "Lakeside": (140000, 1150, 22.0, 21000, 17, 0.012),
    }
    rows = []
    for store, (base, hours0, wage, overhead, heads, creep) in stores.items():
        for i, period in enumerate(MONTHS):
            s = season[i]
            revenue = jitter(base * s)
            hours = jitter(hours0 * (0.8 + 0.2 * s), 0.015)
            cogs = revenue * jitter(0.58, 0.01)
            labor = hours * wage * (1 + creep * i)
            expenses = cogs + labor + jitter(overhead, 0.03)
            bud_labor = hours0 * (0.8 + 0.2 * s) * wage
            bud_rev = base * s * 1.03
            rows.append({
                "period": period, "entity": store, "revenue": round(revenue), "expenses": round(expenses),
                "cogs": round(cogs), "labor_cost": round(labor), "budget_revenue": round(bud_rev),
                "budget_expenses": round(bud_rev * 0.58 + bud_labor + overhead),
                "units_output": round(revenue / jitter(42, 0.03)), "labor_hours": round(hours, 1),
                "headcount": heads + (4 if i >= 10 else 0), "customers": round(revenue / jitter(61, 0.03)),
            })
    return pd.DataFrame(rows)


def services() -> pd.DataFrame:
    practices = {   # headcount (start, from-month index, new), hourly rate, rate drift/mo, utilization (start, end), cost/head, overhead
        "Advisory": ((14, 6, 15), 168, 0.0, (0.74, 0.74), 9400, 41000, (31, 38)),
        "Implementation": ((22, 8, 26), 131, -0.006, (0.71, 0.66), 7100, 52000, (18, 22)),
    }
    rows = []
    for name, ((h0, h_at, h1), rate, drift, (u0, u1), per_head, overhead, (c0, c1)) in practices.items():
        for i, period in enumerate(MONTHS):
            heads = h1 if i >= h_at else h0
            hours = heads * 152 * jitter(0.97, 0.01)
            util = u0 + (u1 - u0) * i / 11
            revenue = hours * util * rate * (1 + drift * i) * jitter(1, 0.01)
            labor = heads * per_head * (1.03 if i >= 6 else 1.0)
            expenses = labor + jitter(overhead, 0.03)
            rows.append({
                "period": period, "entity": name, "revenue": round(revenue), "expenses": round(expenses),
                "labor_cost": round(labor), "budget_revenue": round(h0 * 152 * u0 * rate * (1 + 0.004 * i)),
                "budget_expenses": None if i < 2 else round(h0 * per_head + overhead + (i >= 6) * 12000),
                "labor_hours": round(hours, 1), "headcount": heads,
                "customers": round(c0 + (c1 - c0) * i / 11),
            })
    return pd.DataFrame(rows)


def recreation() -> pd.DataFrame:
    util = [0.22, 0.20, 0.28, 0.36, 0.48, 0.66, 0.78, 0.76, 0.52, 0.38, 0.26, 0.34]
    sites = {   # daily capacity, spend per visit, base hours, wage, fixed overhead, variable cost/visit, headcount by season
        "Main Park": (1200, 24, 7500, 19.5, 140000, 3.5, (34, 58)),
        "Rentals & Zipline": (220, 46, 3600, 21.0, 22000, 7.0, (16, 26)),
    }
    rows = []
    for site, (cap_day, spend, hours0, wage, overhead, var, (low, high)) in sites.items():
        for i, period in enumerate(MONTHS):
            capacity = cap_day * DAYS[i]
            visits = round(capacity * jitter(util[i], 0.04))
            revenue = visits * jitter(spend, 0.02)
            hours = hours0 * (0.55 + 0.9 * util[i]) * jitter(1, 0.02)
            labor = hours * wage
            expenses = labor + overhead + visits * var
            summer = 5 <= i <= 8
            rows.append({
                "period": period, "entity": site, "revenue": round(revenue), "expenses": round(expenses),
                "labor_cost": round(labor), "budget_revenue": round(capacity * util[i] * spend * 1.02),
                "budget_expenses": round(hours0 * (0.55 + 0.9 * util[i]) * wage + overhead + capacity * util[i] * var),
                "labor_hours": round(hours, 1),
                # headcount was not recorded at the rental site in two months (deliberate missing data)
                "headcount": None if (site == "Rentals & Zipline" and i in (6, 7)) else (high if summer else low),
                "customers": visits, "capacity": capacity,
            })
    return pd.DataFrame(rows)


def main() -> None:
    retail().to_csv(OUT / "retail-harborview.csv", index=False)
    services().to_csv(OUT / "professional-services-lindqvist.csv", index=False)
    recreation().to_excel(OUT / "recreation-pinecrest.xlsx", index=False, sheet_name="Monthly", engine="openpyxl")
    print("Wrote 3 sample datasets to", OUT)


if __name__ == "__main__":
    main()
