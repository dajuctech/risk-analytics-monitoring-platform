"""Monthly reporting pack (PRD 14.10).

Writes Markdown and HTML reports with charts and plain-English commentary generated from the
numbers, so the words always match the data:

    reports/monthly/portfolio_report_<month>.md|html
    reports/monthly/monitoring_summary_<month>.md|html
    reports/monthly/early_warning_report_<month>.md|html
    reports/governance/fairness_summary_<month>.md|html
    reports/governance/data_quality_report.md|html
    reports/index.md
"""

from __future__ import annotations

import json
from pathlib import Path

import markdown
import numpy as np
import pandas as pd

from src.config.settings import Settings
from src.metrics.fairness import FAIRNESS_LIMITATIONS, describe_flag
from src.reporting import charts
from src.utils.definitions import ALERT_OWNERS, FAIRNESS_DIMENSIONS, METRICS, SEVERITY_ORDER
from src.utils.logger import get_logger

log = get_logger(__name__)

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{title}</title>
<style>
body {{ font-family: -apple-system, Segoe UI, Roboto, sans-serif; max-width: 1000px; margin: 2rem auto;
       padding: 0 1rem; color: #222; line-height: 1.5; }}
table {{ border-collapse: collapse; margin: 1rem 0; font-size: 0.9rem; }}
th, td {{ border: 1px solid #ddd; padding: 4px 8px; text-align: left; }}
th {{ background: #f3f5f8; }}
img {{ max-width: 100%; border: 1px solid #eee; }}
code {{ background: #f3f5f8; padding: 0 3px; }}
</style></head><body>
{body}
</body></html>
"""


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------
def money(v) -> str:
    if v is None or pd.isna(v):
        return "n/a"
    return f"${v / 1e6:,.2f}m" if abs(v) >= 1e6 else f"${v:,.0f}"


def pct(v, digits: int = 1) -> str:
    return "n/a" if v is None or pd.isna(v) else f"{v:.{digits}%}"


def change_sentence(label: str, cur, prev, kind: str = "pct", good_when_up: bool = True) -> str:
    if prev is None or pd.isna(prev) or pd.isna(cur):
        return f"{label} was {pct(cur) if kind == 'pct' else money(cur)}."
    if kind == "pct":
        diff = (cur - prev) * 100
        if abs(diff) < 0.5:
            return f"{label} was steady at {pct(cur)}."
        direction = "up" if diff > 0 else "down"
        tone = "improvement" if (diff > 0) == good_when_up else "deterioration"
        return f"{label} was {pct(cur)}, {direction} {abs(diff):.1f} points on last month ({tone})."
    rel = (cur - prev) / prev if prev else np.nan
    if pd.isna(rel) or abs(rel) < 0.01:
        return f"{label} was {money(cur)}, flat on last month."
    return f"{label} was {money(cur)}, {'up' if rel > 0 else 'down'} {abs(rel):.0%} on last month."


def md_table(df: pd.DataFrame, formats: dict[str, str] | None = None) -> str:
    formats = formats or {}
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, row in df.iterrows():
        cells = []
        for c in cols:
            v = row[c]
            f = formats.get(c)
            if f == "pct":
                cells.append(pct(v))
            elif f == "money":
                cells.append(money(v))
            elif f and not pd.isna(v):
                cells.append(format(v, f))
            else:
                cells.append("" if pd.isna(v) else str(v))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def write_report(path: Path, title: str, body_md: str) -> list[Path]:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = f"# {title}\n\n{body_md.strip()}\n"
    path.write_text(text)
    html = markdown.markdown(text, extensions=["tables"])
    html_path = path.with_suffix(".html")
    html_path.write_text(HTML_TEMPLATE.format(title=title, body=html))
    return [path, html_path]


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------
def portfolio_report(t, month, months, chart_rel) -> str:
    p = t["portfolio_summary"].set_index("reporting_month")
    d = t["delinquency_summary"].set_index("reporting_month")
    cur = p.loc[month]
    prev = p.loc[months[months.index(month) - 1]] if months.index(month) > 0 else None
    dcur = d.loc[month]
    g = lambda col: None if prev is None else prev[col]  # noqa: E731
    alerts = t["alerts"][t["alerts"]["reporting_month"] == month]
    credit_alerts = alerts[alerts["rule"] != "data_quality"]

    headline = [
        change_sentence("Financed volume", cur["financed_volume"], g("financed_volume"), kind="money"),
        change_sentence("Approval rate", cur["approval_rate"], g("approval_rate")),
        change_sentence("Repayment rate", cur["repayment_rate"], g("repayment_rate")),
        change_sentence("PAR30", cur["portfolio_at_risk_30"], g("portfolio_at_risk_30"), good_when_up=False),
    ]
    by_partner = t["application_summary"]
    by_partner = by_partner[by_partner["reporting_month"] == month][
        ["partner_id", "partner_name", "applications", "approvals", "approval_rate", "mean_score"]
    ]
    seg = t["alert_inputs"]
    seg = seg[(seg["month"] == month) & (seg["dimension"] == "partner_id")][
        ["group", "active_loans", "outstanding_balance", "par30"]
    ].rename(columns={"group": "partner_id"})
    by_partner = by_partner.merge(seg, on="partner_id", how="left").sort_values("par30", ascending=False)

    kpis = pd.DataFrame(
        [
            ("Financed volume", money(cur["financed_volume"])),
            ("Loans disbursed", f"{int(cur['loans_disbursed']):,}"),
            ("Average loan size", money(cur["average_loan_size"])),
            ("Applications", f"{int(cur['applications']):,}"),
            ("Approval rate", pct(cur["approval_rate"])),
            ("Decline rate", pct(cur["decline_rate"])),
            ("Repeat borrowing rate", pct(cur["repeat_borrowing_rate"])),
            ("Repayment rate", pct(cur["repayment_rate"])),
            ("Active portfolio (loans)", f"{int(cur['active_portfolio_count']):,}"),
            ("Outstanding balance", money(cur["outstanding_balance"])),
            ("Portfolio at risk (PAR30)", pct(cur["portfolio_at_risk_30"])),
            ("Delinquent balance share", pct(dcur["delinquent_balance_share"])),
            ("Write-offs / recoveries", f"{money(dcur['write_offs'])} / {money(dcur['recoveries'])}"),
            ("Net loss (3-month avg)", money(dcur["net_loss_trend_3m"])),
            ("Top risk flag", f"`{cur['top_risk_flag']}`"),
        ],
        columns=["Metric", month],
    )
    watch = (
        "\n".join(
            f"- **{a.severity.upper()}** `{a.rule}` ({a.scope}): {a.message}"
            for a in credit_alerts.itertuples()
        )
        or "- No credit alerts this month."
    )
    return f"""
Reporting month: **{month}** | Data cut-off: end of {month} | Currency: USD (synthetic data)

## Headlines
{chr(10).join(f"- {h}" for h in headline)}

## What needs attention
{watch}

See the [early warning report](early_warning_report_{month}.md) for owners and next steps.

## Key metrics
{md_table(kpis)}

![Portfolio trend]({chart_rel}/portfolio_trend.png)

![PAR trend]({chart_rel}/par_trend.png)

![DPD buckets]({chart_rel}/dpd_buckets.png)

![Roll rates]({chart_rel}/roll_rates.png)

![Losses]({chart_rel}/losses.png)

## Partners this month (sorted by PAR30)
{md_table(by_partner, {"approval_rate": "pct", "mean_score": ".2f", "outstanding_balance": "money", "par30": "pct", "active_loans": ".0f"})}

![PAR30 by partner]({chart_rel}/segment_par_partner.png)

## Notes
- Repayment rate for the latest months is lower partly because late payments are still arriving.
- Definitions: see `docs/metrics_dictionary.md`. PAR30 = {METRICS["portfolio_at_risk"].formula}.
"""


def monitoring_report(t, month, settings: Settings, chart_rel, highlight) -> str:
    sm = t["score_monitoring"].set_index("reporting_month").loc[month]
    fd = t["feature_drift"]
    fd = fd[fd["reporting_month"] == month][["feature", "kind", "psi", "status"]].sort_values(
        "psi", ascending=False
    )
    ss = t["segment_stability"]
    ss = ss[(ss["reporting_month"] == month) & ss["psi"].notna()].sort_values("psi", ascending=False).head(8)
    ss = ss[
        [
            "dimension",
            "group",
            "n_scored",
            "mean_score",
            "baseline_mean_score",
            "psi",
            "ks_pvalue",
            "approval_rate",
            "baseline_approval_rate",
        ]
    ]
    cc = t["champion_challenger"]
    matured = cc.dropna(subset=["auc_champion"])
    cc_text = "Not enough matured cohorts yet."
    if len(matured):
        a1, a2 = matured["auc_champion"].mean(), matured["auc_challenger"].mean()
        better = "better" if a2 > a1 + 0.01 else ("worse" if a2 < a1 - 0.01 else "about the same")
        cc_text = (
            f"Across {len(matured)} matured cohorts the challenger v2.0 separates good and bad loans "
            f"{better} than the live champion v1.0 (average AUC {a2:.2f} vs {a1:.2f}). Decision "
            f"agreement this month: {pct(cc.set_index('reporting_month')['decision_agreement'].get(month))}."
        )
    status_text = {
        "stable": "The overall score distribution is stable against the baseline.",
        "monitor": "The overall score distribution has moved enough to monitor.",
        "significant": "The overall score distribution has shifted significantly.",
    }.get(sm["drift_status"], "Not enough data to judge drift.")
    seg_shift = ss[ss["psi"] >= 0.25]
    seg_text = (
        "Segment view: "
        + "; ".join(f"{r.dimension} {r.group} (PSI {r.psi:.2f})" for r in seg_shift.itertuples())
        + " moved away from their own baseline - a whole-portfolio PSI can hide this."
        if len(seg_shift)
        else "No segment shows a large score shift."
    )
    return f"""
Reporting month: **{month}** | Live model: **{sm["model_version"]}** | Baseline: first {settings.baseline_months} reporting months

## Summary
- {status_text} PSI **{sm["psi"]:.3f}** ({sm["drift_status"]}), KS statistic {sm["ks_statistic"]:.3f} (p = {sm["ks_pvalue"]:.3f}).
- Mean score {sm["mean_score"]:.3f}; approval rate {pct(sm["approval_rate"])} vs {pct(sm["baseline_approval_rate"])} at baseline ({sm["approval_rate_change_pp"]:+.1f} points).
- {seg_text}
- {cc_text}

![Score distribution]({chart_rel}/score_distribution.png)

![PSI trend]({chart_rel}/psi_trend.png)

## Input (feature) drift
{md_table(fd, {"psi": ".3f"})}

## Most-shifted segments
{md_table(ss, {"mean_score": ".2f", "baseline_mean_score": ".2f", "psi": ".2f", "ks_pvalue": ".4f", "approval_rate": "pct", "baseline_approval_rate": "pct"})}

## Champion vs challenger
![Champion vs challenger]({chart_rel}/champion_challenger.png)

{md_table(cc[["reporting_month", "approval_rate_champion", "approval_rate_challenger", "decision_agreement", "auc_champion", "auc_challenger"]], {"approval_rate_champion": "pct", "approval_rate_challenger": "pct", "decision_agreement": "pct", "auc_champion": ".3f", "auc_challenger": ".3f"})}

## How to read this
- PSI below 0.10 = stable, 0.10-0.25 = monitor, above 0.25 = significant shift.
- AUC needs 3 months of repayment history, so the most recent cohorts are blank.
- AUC is measured on approved loans only (we never see how declined applicants would have repaid).
"""


def early_warning_report(t, month) -> str:
    a = t["alerts"]
    cur = a[a["reporting_month"] == month].copy()
    cur["rank"] = cur["severity"].map(SEVERITY_ORDER)
    cur = cur.sort_values("rank", ascending=False)
    history = a.groupby(["reporting_month", "severity"]).size().unstack(fill_value=0).reset_index()
    counts = cur["severity"].value_counts().to_dict()
    sections = []
    for rule, group in cur.groupby("rule", sort=False):
        o = ALERT_OWNERS[rule]
        items = "\n".join(f"- **{r.severity.upper()}** ({r.scope}): {r.message}" for r in group.itertuples())
        sections.append(
            f"### `{rule}`\n**Owner:** {o['owner']} | **Layer:** {o['layer']}\n\n{items}\n\n**Next step:** {o['next_step']}\n"
        )
    body = "\n".join(sections) or "No alerts this month."
    return f"""
Reporting month: **{month}** | Alerts: **{len(cur)}** (high {counts.get("high", 0)}, medium {counts.get("medium", 0)}, low {counts.get("low", 0)})

Every alert names an owner and the layer of the platform to look at. That is the feedback
loop: credit alerts go to Credit Risk / Collections, drift alerts go to Analytics (and back to
Data Engineering if the inputs look broken), data-quality alerts go to Data Engineering.

## Alerts this month
{body}

## Alert history (count by severity)
{md_table(history)}

Thresholds: see `ALERT_THRESHOLDS` in `src/utils/definitions.py` and `docs/metrics_dictionary.md`.
"""


def fairness_report(t, month, chart_rel) -> str:
    f = t["fairness_summary"]
    f = f[f["reporting_month"] == month]
    window_start = f["window_start"].iloc[0]
    parts = []
    for dim in FAIRNESS_DIMENSIONS:
        g = f[f["dimension"] == dim]
        ref = (
            g[~g["small_sample"].astype(bool)].sort_values("approval_rate").iloc[-1]
            if (~g["small_sample"].astype(bool)).any()
            else None
        )
        notes = [
            describe_flag(r, None if ref is None else ref["bad_rate_3m"])
            for _, r in g[g["flag"].astype(bool)].iterrows()
        ]
        table = md_table(
            g[
                [
                    "group",
                    "applications",
                    "approval_rate",
                    "approval_ratio_vs_highest",
                    "mean_score",
                    "matured_loans",
                    "bad_rate_3m",
                    "flag",
                ]
            ],
            {
                "approval_rate": "pct",
                "approval_ratio_vs_highest": ".2f",
                "mean_score": ".2f",
                "bad_rate_3m": "pct",
            },
        )
        note_text = "\n".join(f"- {n}" for n in notes) or "- No group flagged."
        parts.append(f"### {dim}\n{table}\n\n{note_text}\n")
    flagged = int(f["flag"].astype(bool).sum())
    return f"""
Window: **{window_start} to {month}** (6 months of applications) | Groups flagged: **{flagged}**

This is a **descriptive** review. A flag means "look closer", not "this is bias". Each flagged
group's repayment outcome (bad rate) is shown next to its approval rate: a group that is
approved less often but repays just as well is the most important case to review.

![Approval rate by group]({chart_rel}/fairness_approval.png)

{chr(10).join(parts)}

## Limitations
{chr(10).join(f"- {x}" for x in FAIRNESS_LIMITATIONS)}
"""


def data_quality_report(t) -> str:
    v = t["validation_summary"].copy()
    rules = {}
    for r in v["rejected_by_rule"]:
        for k, n in json.loads(r).items():
            rules[k] = rules.get(k, 0) + n
    corrected = {}
    for r in v["corrected_by_rule"]:
        for k, n in json.loads(r).items():
            corrected[k] = corrected.get(k, 0) + n
    rules_df = pd.DataFrame(sorted(rules.items(), key=lambda x: -x[1]), columns=["rule", "records_rejected"])
    corr_df = pd.DataFrame(sorted(corrected.items(), key=lambda x: -x[1]), columns=["rule", "corrections"])
    return f"""
Every raw record passes through `src/data/validate.py` before any metric is calculated.
Rejected records are removed and logged in `data/processed/rejected_records.csv` with the rule
that caught them; safe fixes (e.g. `"URBAN "` -> `"urban"`) are logged in `data/processed/corrections.csv`.

## Per table
{md_table(v[["table", "rows_in", "rows_clean", "rows_rejected", "rows_corrected", "rejection_rate"]], {"rejection_rate": ".2%"})}

## Rejections by rule
{md_table(rules_df) if len(rules_df) else "None."}

## Corrections by rule
{md_table(corr_df) if len(corr_df) else "None."}

## Why this matters downstream
- A duplicated application would double-count approvals; a broken loan -> application link
  would put a loan in no segment; an impossible DPD would distort PAR and roll rates.
- When a table's rejection rate passes the threshold, an early-warning `data_quality` alert goes
  to Data Engineering - this is how monitoring feeds back into the data layer.
"""


def build_reports(
    tables: dict[str, pd.DataFrame], months: list[str], settings: Settings, month: str | None = None
) -> list[Path]:
    month = month or months[-1]
    t = tables
    cd = settings.charts_dir
    baseline = months[: settings.baseline_months]

    # Pick the segment with the highest PSI this month to highlight on the drift chart.
    ss = t["segment_stability"]
    top = ss[(ss["reporting_month"] == month) & ss["psi"].notna()].sort_values("psi", ascending=False)
    highlight = f"{top.iloc[0]['dimension']}={top.iloc[0]['group']}" if len(top) else None

    charts.portfolio_trend(t["portfolio_summary"], cd / "portfolio_trend.png")
    charts.par_trend(t["delinquency_summary"], cd / "par_trend.png")
    charts.dpd_buckets(t["dpd_buckets"], cd / "dpd_buckets.png")
    charts.roll_rate_trend(t["roll_rates"], cd / "roll_rates.png")
    charts.losses(t["delinquency_summary"], cd / "losses.png")
    charts.score_distribution(t["fact_applications"], baseline, month, cd / "score_distribution.png")
    charts.psi_trend(t["score_monitoring"], ss, cd / "psi_trend.png", highlight)
    charts.segment_par_heatmap(t["alert_inputs"], "partner_id", cd / "segment_par_partner.png")
    charts.fairness_approval(t["fairness_summary"], month, cd / "fairness_approval.png")
    charts.champion_challenger(t["champion_challenger"], cd / "champion_challenger.png")

    rel = "../charts"
    md, gd = settings.monthly_dir, settings.governance_dir
    out: list[Path] = []
    out += write_report(
        md / f"portfolio_report_{month}.md",
        f"Monthly Portfolio Report - {month}",
        portfolio_report(t, month, months, rel),
    )
    out += write_report(
        md / f"monitoring_summary_{month}.md",
        f"Model & Score Monitoring Summary - {month}",
        monitoring_report(t, month, settings, rel, highlight),
    )
    out += write_report(
        md / f"early_warning_report_{month}.md",
        f"Early Warning Report - {month}",
        early_warning_report(t, month),
    )
    out += write_report(
        gd / f"fairness_summary_{month}.md", f"Fairness Summary - {month}", fairness_report(t, month, rel)
    )
    out += write_report(gd / "data_quality_report.md", "Data Quality Report", data_quality_report(t))

    index = f"""Latest reporting month: **{month}**

| Report | Markdown | HTML |
|---|---|---|
| Monthly portfolio report | [md](monthly/portfolio_report_{month}.md) | [html](monthly/portfolio_report_{month}.html) |
| Model & score monitoring | [md](monthly/monitoring_summary_{month}.md) | [html](monthly/monitoring_summary_{month}.html) |
| Early warning report | [md](monthly/early_warning_report_{month}.md) | [html](monthly/early_warning_report_{month}.html) |
| Fairness summary | [md](governance/fairness_summary_{month}.md) | [html](governance/fairness_summary_{month}.html) |
| Data quality report | [md](governance/data_quality_report.md) | [html](governance/data_quality_report.html) |

Charts are in [charts/](charts/). Regenerate everything with `make pipeline`.
"""
    out += write_report(settings.reports_dir / "index.md", "Reporting Pack", index)
    log.info("wrote %d report files and 10 charts for %s", len(out), month)
    return out
