#!/usr/bin/env python3
"""Generate 25 realistic sample small-business markdown notes into ./notes."""

from __future__ import annotations

from pathlib import Path

NOTES: dict[str, str] = {
    "strategy/Q4-Growth-Plan.md": """# Q4 Growth Plan

Our primary objective for Q4 is to reach $120,000 in monthly recurring revenue by expanding [[Retainer Pricing]] packages and converting two pilot engagements into annual contracts.

Key initiatives:
- Focus outbound on mid-market logistics and healthcare operators.
- Pair every [[Discovery Call Playbook]] with a 48-hour diagnostic memo.
- Keep delivery utilization below 82% so [[Onboarding Checklist]] quality never slips.
- Review [[Cash Flow Forecast]] biweekly with the finance lead.
""",
    "strategy/Ideal-Customer-Profile.md": """# Ideal Customer Profile

Northstar Studio serves B2B companies with 25 to 250 employees, $5M–$50M in annual revenue, and fragmented spreadsheet or ERP reporting.

Best-fit buyers:
- VP of Operations or COO feeling reporting lag.
- Head of Finance needing automated [[Cash Flow Forecast]] reconciliation.
- Referrals from [[Meridian Logistics]] and [[Apex Health]] have closed 3x faster than cold outbound.

Disqualify prospects asking for fixed-bid custom apps under $15,000; route them to [[Productized Audit]].
""",
    "strategy/Retainer-Pricing.md": """# Retainer Pricing

We offer three transparent monthly tiers effective this quarter:
- **Core Advisory ($4,500/mo):** Weekly executive sync, dashboard maintenance, and 10 hours of engineering.
- **Growth Partner ($8,500/mo):** Dedicated analyst, biweekly sprint delivery, and SLA response under 4 business hours.
- **Embedded Pod ($15,000/mo):** Full data engineering + ML pipeline ownership, used by [[Meridian Logistics]].

All retainers require a 90-day initial commitment and Net-15 [[Invoice Terms]].
""",
    "strategy/Productized-Audit.md": """# Productized Audit

The 2-week Data Health Audit is priced at $6,500 flat and acts as our primary wedge into [[Ideal Customer Profile]] accounts.

Deliverables:
1. Warehouse & pipeline bottleneck map.
2. Data quality scorecard across top 5 business metrics.
3. 90-day remediation roadmap that naturally converts into [[Retainer Pricing]].

Clients who convert within 14 days receive a $3,000 credit toward month one.
""",
    "strategy/Competitor-Landscape.md": """# Competitor Landscape

We compete against three archetypes:
1. **Big-4 consultancies:** Slow, $150k+ minimums, junior staffing. We win on speed and senior attention.
2. **Freelance marketplaces:** Cheap hourly rates, zero continuity or [[QA Review Process]].
3. **Internal hires:** A senior data engineer costs $175k+ loaded and takes 4 months to recruit.

Our differentiation is documented in [[Q4 Growth Plan]] and proven by [[Apex Health]] case metrics.
""",
    "clients/Meridian-Logistics.md": """# Meridian Logistics

Status: Active Embedded Pod ($15,000/mo) | Renewal: January 15.
Primary contact: Elena Vance, VP Operations.

Scope:
- Automated fleet route-costing pipeline feeding daily margin alerts.
- Reduced weekly reporting prep from 14 hours to 20 minutes.
- Next milestone: predictive detention-fee model due November 30, led by [[Marcus Chen]].

Billing note: Always attach PO #ML-408 per [[Invoice Terms]].
""",
    "clients/Apex-Health.md": """# Apex Health

Status: Active Growth Partner ($8,500/mo) | Renewal: December 1.
Primary contact: Dr. Samuel Ortiz, Chief Operating Officer.

Scope:
- Clinic scheduling utilization dashboard and no-show risk scoring.
- Cut missed appointments by 18% in 60 days using [[Weekly Ops Cadence]] reviews.
- Expansion opportunity: multi-site inventory forecasting pitched in [[Q4 Growth Plan]].
""",
    "clients/Harborline-Retail.md": """# Harborline Retail

Status: Productized Audit ($6,500) — Week 2 of 2.
Primary contact: Priya Nair, Director of Finance.

Findings so far:
- Shopify and NetSuite SKU mappings diverge by 4.2% on returns.
- Recommended converting to Core Advisory under [[Retainer Pricing]] starting next month.
- Final readout scheduled with [[Priya Kapoor]] and [[Marcus Chen]].
""",
    "clients/Cedar-Manufacturing.md": """# Cedar Manufacturing

Status: Proposal Sent ($8,500/mo Growth Partner).
Primary contact: Tom Kowalski, Plant Controller.

Context:
- Wants automated scrap-rate and supplier lead-time tracking.
- Completed [[Discovery Call Playbook]] on Tuesday; technical walkthrough passed.
- Waiting on CFO sign-off; follow up Friday with [[Invoice Terms]] summary.
""",
    "clients/Cobalt-Fintech.md": """# Cobalt Fintech

Status: Paused / Alumni (completed 6-month engagement in August).
Primary contact: Nina Alvarez, Head of Data.

Summary:
- Built their dbt core models and SOC2-ready audit lineage.
- Happy reference account for [[Ideal Customer Profile]] prospects.
- Check in quarterly; may need ML fraud-feature support in Q1.
""",
    "finance/Cash-Flow-Forecast.md": """# Cash Flow Forecast

Current operating cash balance: $184,000 (4.1 months of runway at $44,800 monthly burn).

November projections:
- Expected inflows: $52,500 (Meridian $15k, Apex $8.5k, Harborline $6.5k, backlog $22.5k).
- Fixed payroll & contractors: $34,200.
- Software, cloud & insurance: $4,100.
- Target reserve floor: $150,000 untouched in high-yield treasury.

See [[Tax Reserve Policy]] and [[Expense Policy]] before approving new tools.
""",
    "finance/Invoice-Terms.md": """# Invoice Terms

Standard billing rules for all client engagements:
- Invoices are issued on the 1st of each month (or upon milestone sign-off for [[Productized Audit]]).
- Payment terms: Net-15 via ACH or wire; credit cards incur a 2.9% convenience fee.
- Late fee: 1.5% per month after 10-day grace period; work pauses at 30 days past due.
- Always verify PO numbers for enterprise accounts like [[Meridian Logistics]].
""",
    "finance/Tax-Reserve-Policy.md": """# Tax Reserve Policy

Every client payment triggers an automatic 28% transfer into the dedicated Tax Reserve sub-account.

Quarterly schedule:
- Q1–Q4 estimated federal and state payments due April 15, June 15, September 15, and January 15.
- CPA review happens 10 business days before each deadline.
- Never dip into the tax reserve for operating expenses; escalate to [[Cash Flow Forecast]] review instead.
""",
    "finance/Expense-Policy.md": """# Expense Policy

Guidelines for team purchases and software subscriptions:
- Pre-approved under $250/mo: standard dev tools, books, and client coffee.
- Requires founder sign-off: any new SaaS over $250/mo, travel, or hardware.
- Annual software audit runs every October to cut unused seats before [[Q4 Growth Plan]] budgeting.
- Submit receipts by the 25th of each month.
""",
    "finance/Unit-Economics.md": """# Unit Economics

Healthy studio benchmarks we track monthly:
- Gross margin target: 68% after direct delivery labor.
- Blended effective hourly rate: $215/hr across [[Retainer Pricing]] tiers.
- Customer Acquisition Cost (CAC): $3,800; payback period under 1.5 months on Growth Partner.
- Net Revenue Retention (NRR): 114% over trailing 12 months.
""",
    "operations/Onboarding-Checklist.md": """# Onboarding Checklist

Every new client moves through a 5-day structured kickoff:
1. Countersigned MSA + SOW and initial payment confirmed per [[Invoice Terms]].
2. Shared Slack channel, least-privilege cloud IAM, and 1Password vault provisioned.
3. Kickoff call using [[Discovery Call Playbook]] notes to lock 30-day success metrics.
4. Access verification tested before [[Marcus Chen]] starts data profiling.
5. Day-5 executive status note sent to the client sponsor.
""",
    "operations/Discovery-Call-Playbook.md": """# Discovery Call Playbook

30-minute qualification structure:
- **0–5 min:** Context & trigger event (why now?).
- **5–15 min:** Current stack, manual hours wasted, and decision latency.
- **15–22 min:** Quantify cost of inaction in dollars or hours.
- **22–28 min:** Match to [[Productized Audit]] or [[Retainer Pricing]] and confirm budget authority.
- **28–30 min:** Book next step on the calendar before hanging up.
""",
    "operations/Weekly-Ops-Cadence.md": """# Weekly Ops Cadence

How we run the studio without meeting bloat:
- **Monday 9:00 AM (30 min):** Delivery standup — blockers, utilization, and [[QA Review Process]] queue.
- **Wednesday 1:00 PM (20 min):** Pipeline & [[Cash Flow Forecast]] pulse.
- **Friday 3:00 PM:** Async client Loom updates + internal wins thread.
- Deep-work mornings (9:00–12:00 Tue/Thu) are protected no-meeting blocks.
""",
    "operations/QA-Review-Process.md": """# QA Review Process

No dashboard, SQL model, or ML output ships to a client without a two-person check:
- Automated dbt tests: `not_null`, `unique`, and row-count anomaly bounds.
- Peer review by [[Priya Kapoor]] or [[Marcus Chen]] verifying metric definitions against finance source-of-truth.
- Plain-English executive summary attached to every PR before merging to production.
""",
    "operations/Security-Baseline.md": """# Security Baseline

Non-negotiable hygiene for client data:
- Zero client credentials in git repositories or chat threads; use 1Password + short-lived tokens.
- Full-disk encryption and hardware MFA required on all [[Team Directory]] laptops.
- Client data never leaves approved VPCs; local test fixtures must be synthetic.
- Offboarding revokes all tokens within 2 hours of contract end.
""",
    "team/Team-Directory.md": """# Team Directory

Core studio roster (5 full-time + 1 fractional):
- **Alex Rivera** — Founder & Principal Architect (strategy, sales, executive sponsors).
- **Marcus Chen** — Lead Data Engineer (pipelines, dbt, [[Meridian Logistics]]).
- **Priya Kapoor** — Senior Analytics & ML Lead (modeling, [[Apex Health]], [[QA Review Process]]).
- **Jordan Ellis** — Operations & Client Success ([[Onboarding Checklist]], billing, [[Weekly Ops Cadence]]).
- **Samira Haddad** — Fractional Controller ([[Cash Flow Forecast]], [[Tax Reserve Policy]]).
""",
    "team/Marcus-Chen.md": """# Marcus Chen

Role: Lead Data Engineer | Capacity: 35 billable hrs/wk.
Strengths: DuckDB, Snowflake, Python ETL, dbt, and cloud IAM.

Current allocation:
- 20 hrs/wk on [[Meridian Logistics]] route-costing and detention model.
- 10 hrs/wk on [[Harborline Retail]] SKU reconciliation.
- 5 hrs/wk internal tooling and [[Security Baseline]] automation.
""",
    "team/Priya-Kapoor.md": """# Priya Kapoor

Role: Senior Analytics & ML Lead | Capacity: 35 billable hrs/wk.
Strengths: Forecasting, experimentation, scikit-learn, and executive storytelling.

Current allocation:
- 18 hrs/wk on [[Apex Health]] no-show model and clinic utilization.
- 10 hrs/wk supporting [[Harborline Retail]] audit readout.
- 7 hrs/wk leading [[QA Review Process]] and [[Hiring Roadmap]] interviews.
""",
    "team/Hiring-Roadmap.md": """# Hiring Roadmap

Next two roles triggered by [[Q4 Growth Plan]] revenue milestones:
1. **Analytics Engineer (Full-Time):** Triggered at $105,000 MRR to relieve [[Marcus Chen]] on core dbt builds.
2. **Part-Time Solutions Designer:** Triggered at $125,000 MRR for executive dashboard polish.

All candidates complete a paid 3-hour realistic work sample instead of whiteboard trivia.
""",
    "team/PTO-and-Coverage.md": """# PTO and Coverage

Policy: Minimum 15 days PTO encouraged per year, plus major holidays.
Coverage rules:
- Log planned PTO in [[Weekly Ops Cadence]] at least 2 weeks ahead.
- Assign a named backup from [[Team Directory]] for every active client channel.
- Handover doc must link active PRs, client contacts, and [[Onboarding Checklist]] status.
""",
}


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    notes_dir = root / "notes"
    for rel_path, content in NOTES.items():
        target = notes_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content.strip() + "\n", encoding="utf-8")
    print(f"Seeded {len(NOTES)} notes into {notes_dir}")


if __name__ == "__main__":
    main()
