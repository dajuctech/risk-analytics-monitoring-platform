"""Business-friendly charts for the monthly reporting pack (matplotlib + seaborn, saved as PNG)."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # no screen needed (servers, Docker, CI)

import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker as mtick  # noqa: E402
import pandas as pd  # noqa: E402
import seaborn as sns  # noqa: E402

from src.utils.definitions import DPD_BUCKETS, FAIRNESS_DIMENSIONS, PSI_THRESHOLDS  # noqa: E402

sns.set_theme(style="whitegrid", context="notebook")
BLUE, ORANGE, RED, GREEN, GREY = "#2F6690", "#D9822B", "#C0392B", "#3A7D44", "#7F8C8D"
BUCKET_COLOURS = ["#3A7D44", "#F4D35E", "#EE964B", "#F95738", "#8E1B1B"]


def _save(fig, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return path


def _short(months: pd.Series) -> list[str]:
    return [pd.Period(m).strftime("%b %y") for m in months]


def portfolio_trend(portfolio: pd.DataFrame, path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(10, 4.2))
    x = _short(portfolio["reporting_month"])
    ax.bar(x, portfolio["financed_volume"] / 1000, color=BLUE, alpha=0.85, label="Financed volume ($k)")
    ax.set_ylabel("Financed volume ($k)")
    ax2 = ax.twinx()
    ax2.plot(x, portfolio["approval_rate"], color=ORANGE, marker="o", label="Approval rate")
    ax2.plot(x, portfolio["repayment_rate"], color=GREEN, marker="s", label="Repayment rate")
    ax2.yaxis.set_major_formatter(mtick.PercentFormatter(1.0))
    ax2.set_ylim(0, 1.05)
    ax2.grid(False)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="lower left", fontsize=8)
    ax.set_title("Financed volume, approval rate and repayment rate")
    ax.tick_params(axis="x", rotation=45)
    return _save(fig, path)


def par_trend(delinquency: pd.DataFrame, path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(10, 4))
    x = _short(delinquency["reporting_month"])
    ax.plot(x, delinquency["delinquent_balance_share"], color=GREY, marker=".", label="Any arrears (DPD > 0)")
    ax.plot(x, delinquency["par30"], color=ORANGE, marker="o", label="PAR30")
    ax.plot(x, delinquency["par60"], color=RED, marker="o", label="PAR60")
    ax.plot(x, delinquency["par90"], color="#8E1B1B", marker="o", label="PAR90")
    ax.yaxis.set_major_formatter(mtick.PercentFormatter(1.0))
    ax.set_title("Portfolio at risk (share of outstanding balance)")
    ax.legend(fontsize=8)
    ax.tick_params(axis="x", rotation=45)
    return _save(fig, path)


def dpd_buckets(buckets: pd.DataFrame, path: Path) -> Path:
    pivot = buckets.pivot(index="reporting_month", columns="bucket", values="balance_share")[DPD_BUCKETS]
    pivot = pivot.drop(columns="current")
    fig, ax = plt.subplots(figsize=(10, 4))
    bottom = None
    for bucket, colour in zip(pivot.columns, BUCKET_COLOURS[1:], strict=True):
        ax.bar(_short(pivot.index.to_series()), pivot[bucket], bottom=bottom, color=colour, label=bucket)
        bottom = pivot[bucket] if bottom is None else bottom + pivot[bucket]
    ax.yaxis.set_major_formatter(mtick.PercentFormatter(1.0))
    ax.set_title("Delinquent balance by DPD bucket (share of outstanding)")
    ax.legend(title="DPD", fontsize=8)
    ax.tick_params(axis="x", rotation=45)
    return _save(fig, path)


def roll_rate_trend(rolls: pd.DataFrame, path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(10, 4))
    for bucket, colour in zip(DPD_BUCKETS, BUCKET_COLOURS, strict=True):
        r = rolls[rolls["from_bucket"] == bucket]
        if r.empty:
            continue
        ax.plot(
            _short(r["reporting_month"]),
            r["roll_rate"],
            marker="o",
            color=colour,
            label=f"{bucket} -> {r['to_bucket'].iloc[0]}",
        )
    ax.yaxis.set_major_formatter(mtick.PercentFormatter(1.0))
    ax.set_title("Roll rates: share of loans moving to a worse bucket")
    ax.legend(fontsize=8)
    ax.tick_params(axis="x", rotation=45)
    return _save(fig, path)


def losses(delinquency: pd.DataFrame, path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(10, 4))
    x = _short(delinquency["reporting_month"])
    ax.bar(x, delinquency["write_offs"] / 1000, color=RED, alpha=0.8, label="Write-offs ($k)")
    ax.bar(
        x, -delinquency["recoveries"] / 1000, color=GREEN, alpha=0.8, label="Recoveries ($k, shown below 0)"
    )
    ax.plot(
        x,
        delinquency["net_loss_trend_3m"] / 1000,
        color="black",
        marker="o",
        label="Net loss, 3-month average ($k)",
    )
    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_title("Write-offs, recoveries and net loss trend")
    ax.legend(fontsize=8)
    ax.tick_params(axis="x", rotation=45)
    return _save(fig, path)


def score_distribution(fact_apps: pd.DataFrame, baseline_months: list[str], month: str, path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(8, 4))
    base = fact_apps[fact_apps["reporting_month"].isin(baseline_months)]["score"]
    cur = fact_apps[fact_apps["reporting_month"] == month]["score"]
    sns.kdeplot(
        base, ax=ax, fill=True, color=BLUE, label=f"Baseline ({baseline_months[0]} to {baseline_months[-1]})"
    )
    sns.kdeplot(cur, ax=ax, fill=True, color=ORANGE, label=month)
    ax.set_xlim(0, 1)
    ax.set_xlabel("Champion score (higher = safer)")
    ax.set_title("Score distribution: baseline vs this month")
    ax.legend(fontsize=8)
    return _save(fig, path)


def psi_trend(
    score_mon: pd.DataFrame, seg_stab: pd.DataFrame, path: Path, highlight: str | None = None
) -> Path:
    fig, ax = plt.subplots(figsize=(10, 4))
    x = _short(score_mon["reporting_month"])
    ax.plot(x, score_mon["psi"], color=BLUE, marker="o", label="Whole portfolio")
    if highlight:
        dim, group = highlight.split("=", 1)
        s = seg_stab[(seg_stab["dimension"] == dim) & (seg_stab["group"] == group)]
        s = s.set_index("reporting_month").reindex(score_mon["reporting_month"])
        ax.plot(x, s["psi"].to_numpy(), color=RED, marker="o", label=f"{dim} {group}")
    ax.axhline(PSI_THRESHOLDS["monitor"], color=ORANGE, linestyle="--", label="Monitor (0.10)")
    ax.axhline(PSI_THRESHOLDS["significant"], color=RED, linestyle="--", label="Significant (0.25)")
    ax.set_title("Score drift (PSI vs baseline)")
    ax.legend(fontsize=8)
    ax.tick_params(axis="x", rotation=45)
    return _save(fig, path)


def segment_par_heatmap(alert_inputs: pd.DataFrame, dimension: str, path: Path) -> Path:
    d = alert_inputs[alert_inputs["dimension"] == dimension]
    pivot = d.pivot(index="group", columns="month", values="par30")
    pivot.columns = _short(pivot.columns.to_series())
    fig, ax = plt.subplots(figsize=(11, 0.45 * len(pivot) + 1.6))
    sns.heatmap(pivot, ax=ax, cmap="Reds", annot=True, fmt=".0%", cbar=False, annot_kws={"size": 7})
    ax.set_title(f"PAR30 by {dimension} and month")
    ax.set_xlabel("")
    ax.set_ylabel("")
    return _save(fig, path)


def fairness_approval(fairness: pd.DataFrame, month: str, path: Path) -> Path:
    f = fairness[fairness["reporting_month"] == month]
    fig, axes = plt.subplots(1, len(FAIRNESS_DIMENSIONS), figsize=(16, 4), sharey=True)
    for ax, dim in zip(axes, FAIRNESS_DIMENSIONS, strict=True):
        g = f[f["dimension"] == dim].sort_values("approval_rate")
        colours = [RED if flag else BLUE for flag in g["flag"]]
        ax.barh(g["group"], g["approval_rate"], color=colours)
        ax.xaxis.set_major_formatter(mtick.PercentFormatter(1.0))
        ax.set_title(dim, fontsize=10)
        ax.set_xlim(0, 1)
    fig.suptitle("Approval rate by group (red = approval ratio below 0.80 of the highest group)")
    return _save(fig, path)


def champion_challenger(champ: pd.DataFrame, path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(9, 4))
    c = champ.dropna(subset=["auc_champion"])
    x = _short(c["reporting_month"])
    ax.plot(x, c["auc_champion"], marker="o", color=BLUE, label="Champion v1.0 (live)")
    ax.plot(x, c["auc_challenger"], marker="o", color=GREEN, label="Challenger v2.0 (shadow)")
    ax.axhline(0.5, color=GREY, linestyle=":", label="Coin flip")
    ax.set_ylim(0.4, 1.0)
    ax.set_title("Model separation (AUC) by loan cohort - matured cohorts only")
    ax.legend(fontsize=8)
    ax.tick_params(axis="x", rotation=45)
    return _save(fig, path)
