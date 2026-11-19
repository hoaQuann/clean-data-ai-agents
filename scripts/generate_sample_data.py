"""Generate a realistic dirty Support Tickets CSV for testing & demos."""

from __future__ import annotations

import random
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd


def generate_support_tickets_csv(output_path: Path, n_rows: int = 240, seed: int = 42) -> Path:
    rng = random.Random(seed)
    np_rng = np.random.default_rng(seed)

    start_dt = date(2026, 1, 1)
    issues = [
        ("Billing Error", "High"),
        ("Login Failure", "Critical"),
        ("Feature Request", "Low"),
        ("Performance Slow", "High"),
        ("Data Sync Bug", "Medium"),
        ("Account Setup", "Low"),
    ]
    segments = [
        ("Enterprise", "North America"),
        ("Enterprise", "APAC"),
        ("Mid-Market", "APAC"),
        ("Mid-Market", "Europe"),
        ("SMB", "APAC"),
        ("SMB", "North America"),
    ]
    products = [
        ("Cloud Analytics Pro", "Annual"),
        ("Data Sync Hub", "Annual"),
        ("BI Connector", "Monthly"),
        ("Starter Suite", "Monthly"),
    ]
    routes = [
        ("Live Chat", "Tier 1 -> Tier 2"),
        ("Email", "Tier 1 Direct"),
        ("Phone", "VIP Escalation"),
        ("Web Portal", "Self-Service -> Tier 1"),
    ]

    rows = []
    for i in range(1, n_rows + 1):
        created = start_dt + timedelta(days=rng.randint(0, 290))
        issue_type, priority = rng.choice(issues)
        customer_segment, region = rng.choice(segments)
        product_name, plan_type = rng.choice(products)
        support_channel, escalation_path = rng.choice(routes)

        base_hours = {"Critical": 5.5, "High": 11.0, "Medium": 22.0, "Low": 36.0}[priority]
        resolution_hours = max(0.8, round(float(np_rng.normal(base_hours, base_hours * 0.3)), 2))
        first_response_mins = max(2.0, round(float(np_rng.normal(28.0 if support_channel != "Email" else 95.0, 14.0)), 1))
        support_cost = round(18.0 + resolution_hours * 4.75 + float(np_rng.normal(0, 6.5)), 2)
        support_cost = max(12.0, support_cost)

        # CSAT correlates inversely with resolution hours
        csat_raw = 4.9 - (resolution_hours / 28.0) + float(np_rng.normal(0, 0.45))
        csat_score = int(np.clip(round(csat_raw), 1, 5))
        sla_breached = resolution_hours > (12.0 if priority in ("Critical", "High") else 36.0)

        rows.append(
            {
                "TicketID": f"TK-{10000 + i}",
                "CreatedDate": created.strftime("%Y-%m-%d"),
                "IssueCategory": issue_type,
                "Priority": priority,
                "CustomerSegment": customer_segment,
                "Region": region,
                "ProductName": product_name,
                "PlanType": plan_type,
                "SupportChannel": support_channel,
                "SupportPath": escalation_path,
                "FirstResponseMins": first_response_mins,
                "ResolutionHours": resolution_hours,
                "SupportCost": support_cost,
                "CSATScore": csat_score,
                "IsSLABreached": sla_breached,
            }
        )

    df = pd.DataFrame(rows)

    # Inject realistic data quality issues safely within bounds of n_rows:
    def _idx(i: int) -> int:
        return i % n_rows

    # 1. Missing values & fake nulls
    df.loc[_idx(5), "Region"] = None
    df.loc[_idx(18), "Region"] = "N/A"
    df.loc[_idx(42), "SupportChannel"] = "  Email  "
    df.loc[_idx(14), "ResolutionHours"] = np.nan
    df.loc[_idx(22), "SupportCost"] = np.nan
    df.loc[_idx(31), "PlanType"] = "-"

    # 2. Extreme outliers in ResolutionHours and SupportCost
    df.loc[_idx(12), "ResolutionHours"] = 185.5
    df.loc[_idx(12), "SupportCost"] = 960.0
    df.loc[_idx(39), "ResolutionHours"] = 142.0
    df.loc[_idx(39), "SupportCost"] = 780.5
    df.loc[_idx(47), "FirstResponseMins"] = 410.0

    # 3. Exact duplicate rows
    df = pd.concat([df, df.iloc[[_idx(3), _idx(15), _idx(27)]]], ignore_index=True)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_path, index=False, encoding="utf-8-sig")
    return output_path


if __name__ == "__main__":
    target = Path(__file__).resolve().parent.parent / "sample_data" / "support_tickets_sample.csv"
    out = generate_support_tickets_csv(target)
    print(f"Generated sample dataset: {out}")
