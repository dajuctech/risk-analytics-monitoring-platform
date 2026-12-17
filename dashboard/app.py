"""Streamlit dashboard for the risk analytics platform.

    uv run streamlit run dashboard/app.py --server.port 8502

It reads the same SQLite database through the same service layer as the API
(src/api/services.py), so the dashboard and the API can never disagree.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # make `src` importable

import pandas as pd  # noqa: E402
import plotly.express as px  # noqa: E402
import plotly.graph_objects as go  # noqa: E402
import streamlit as st  # noqa: E402

from src.api.services import AnalyticsStore, DataNotReadyError  # noqa: E402
from src.config.settings import get_settings  # noqa: E402
from src.metrics.fairness import FAIRNESS_LIMITATIONS  # noqa: E402
from src.utils.definitions import ALERT_OWNERS, DPD_BUCKETS, FAIRNESS_DIMENSIONS, METRICS  # noqa: E402

st.set_page_config(page_title="Risk Analytics & Monitoring", page_icon="📊", layout="wide")
BUCKET_COLOURS = dict(zip(DPD_BUCKETS, ["#3A7D44", "#F4D35E", "#EE964B", "#F95738", "#8E1B1B"], strict=True))
SEV_ICON = {"high": "🔴", "medium": "🟠", "low": "🟡"}


@st.cache_resource
def get_store() -> AnalyticsStore:
    return AnalyticsStore(get_settings().db_path)


store = get_store()
try:
    months = store.months()
except DataNotReadyError as exc:
    st.error(f"No data yet. {exc}")
    st.stop()


def pct(v) -> str:
    return "n/a" if v is None or pd.isna(v) else f"{v:.1%}"


def money(v) -> str:
    if v is None or pd.isna(v):
        return "n/a"
    return f"${v / 1e6:,.2f}m" if abs(v) >= 1e6 else f"${v:,.0f}"


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------
st.sidebar.title("Risk Analytics")
month = st.sidebar.selectbox("Reporting month", months[::-1], index=0)
run = store.table("pipeline_runs").iloc[-1]
st.sidebar.caption(
    f"Data from pipeline run {run['run_at']} (seed {run['seed']}).\n\n"
    f"Live model {run['champion_model_version']}, challenger {run['challenger_model_version']}."
)
st.sidebar.markdown(
    "**How the platform connects**\n\n"
    "1. Data Engineering validates raw data\n"
    "2. Analytics computes metrics & alerts\n"
    "3. API / this dashboard serve them\n"
    "4. Docker makes it repeatable\n"
    "5. Alerts feed back to the owners"
)

portfolio = store.table("portfolio_summary")
delinquency = store.table("delinquency_summary")
p = store.portfolio_summary(month)
d = store.delinquency_summary(month)
alerts = store.alerts(month)

st.title(f"Portfolio health — {month}")
tabs = st.tabs(
    ["Overview", "Portfolio", "Delinquency", "Model monitoring", "Fairness", "Alerts", "Data quality"]
)

# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------
with tabs[0]:
    ch = p["change_vs_previous_month"]
    c = st.columns(6)
    c[0].metric(
        "Financed volume",
        money(p["financed_volume"]),
        None if ch["financed_volume"] is None else money(ch["financed_volume"]),
    )
    c[1].metric(
        "Approval rate",
        pct(p["approval_rate"]),
        None if ch["approval_rate_pp"] is None else f"{ch['approval_rate_pp']:+.1f} pts",
    )
    c[2].metric(
        "Repayment rate",
        pct(p["repayment_rate"]),
        None if ch["repayment_rate_pp"] is None else f"{ch['repayment_rate_pp']:+.1f} pts",
    )
    c[3].metric(
        "Active loans",
        f"{p['active_portfolio_count']:,}",
        None if ch["active_portfolio_count"] is None else f"{ch['active_portfolio_count']:+.0f}",
    )
    c[4].metric(
        "PAR30",
        pct(p["portfolio_at_risk_30"]),
        None if ch["portfolio_at_risk_30_pp"] is None else f"{ch['portfolio_at_risk_30_pp']:+.1f} pts",
        delta_color="inverse",
    )
    c[5].metric("Alerts", alerts["count"], f"top: {p['top_risk_flag']}", delta_color="off")

    left, right = st.columns([3, 2])
    with left:
        fig = go.Figure()
        fig.add_bar(
            x=portfolio["reporting_month"],
            y=portfolio["financed_volume"],
            name="Financed volume",
            marker_color="#2F6690",
        )
        fig.add_scatter(
            x=portfolio["reporting_month"],
            y=portfolio["portfolio_at_risk_30"],
            name="PAR30",
            yaxis="y2",
            mode="lines+markers",
            line_color="#C0392B",
        )
        fig.update_layout(
            title="Volume and PAR30",
            yaxis_title="USD",
            height=380,
            yaxis2=dict(overlaying="y", side="right", tickformat=".0%", title="PAR30"),
            legend=dict(orientation="h"),
        )
        st.plotly_chart(fig, width="stretch")
    with right:
        st.subheader("What needs attention")
        credit = [a for a in alerts["alerts"] if a["rule"] != "data_quality"]
        if not credit:
            st.success("No credit alerts this month.")
        for a in credit[:6]:
            st.markdown(f"{SEV_ICON[a['severity']]} **{a['rule']}** · `{a['scope']}`  \n{a['message']}")

# ---------------------------------------------------------------------------
# Portfolio
# ---------------------------------------------------------------------------
with tabs[1]:
    a, b = st.columns(2)
    a.plotly_chart(
        px.bar(portfolio, x="reporting_month", y="financed_volume", title="Financed volume (USD)"),
        width="stretch",
    )
    long = portfolio.melt(
        id_vars="reporting_month", value_vars=["approval_rate", "repayment_rate", "repeat_borrowing_rate"]
    )
    fig = px.line(long, x="reporting_month", y="value", color="variable", markers=True, title="Rates")
    fig.update_yaxes(tickformat=".0%")
    b.plotly_chart(fig, width="stretch")
    st.subheader(f"Partners — {month}")
    apps = store.table("application_summary")
    seg = store.table("alert_inputs")
    seg = seg[(seg["month"] == month) & (seg["dimension"] == "partner_id")][
        ["group", "active_loans", "outstanding_balance", "par30"]
    ]
    tbl = apps[apps["reporting_month"] == month].merge(
        seg.rename(columns={"group": "partner_id"}), on="partner_id", how="left"
    )
    st.dataframe(
        tbl[
            [
                "partner_id",
                "partner_name",
                "applications",
                "approvals",
                "approval_rate",
                "mean_score",
                "active_loans",
                "outstanding_balance",
                "par30",
            ]
        ].sort_values("par30", ascending=False),
        hide_index=True,
        width="stretch",
        column_config={
            "approval_rate": st.column_config.NumberColumn(format="percent"),
            "par30": st.column_config.NumberColumn(format="percent"),
            "outstanding_balance": st.column_config.NumberColumn(format="dollar"),
            "mean_score": st.column_config.NumberColumn(format="%.2f"),
        },
    )

# ---------------------------------------------------------------------------
# Delinquency
# ---------------------------------------------------------------------------
with tabs[2]:
    c = st.columns(5)
    c[0].metric("Any arrears", pct(d["delinquent_balance_share"]))
    c[1].metric("PAR30", pct(d["par30"]))
    c[2].metric("PAR90", pct(d["par90"]))
    c[3].metric("Write-offs", money(d["write_offs"]), f"{d['write_off_count']} loans", delta_color="off")
    c[4].metric("Recovery rate (cumulative)", pct(d["cumulative_recovery_rate"]))
    a, b = st.columns(2)
    buckets = store.table("dpd_buckets")
    fig = px.bar(
        buckets[buckets["bucket"] != "current"],
        x="reporting_month",
        y="balance_share",
        color="bucket",
        color_discrete_map=BUCKET_COLOURS,
        title="Delinquent balance by DPD bucket",
    )
    fig.update_yaxes(tickformat=".0%")
    a.plotly_chart(fig, width="stretch")
    rolls = store.table("roll_rates")
    fig = px.line(
        rolls,
        x="reporting_month",
        y="roll_rate",
        color="from_bucket",
        markers=True,
        title="Roll rate (share moving to a worse bucket)",
        color_discrete_map=BUCKET_COLOURS,
    )
    fig.update_yaxes(tickformat=".0%")
    b.plotly_chart(fig, width="stretch")
    fig = go.Figure()
    fig.add_bar(
        x=delinquency["reporting_month"],
        y=delinquency["write_offs"],
        name="Write-offs",
        marker_color="#C0392B",
    )
    fig.add_bar(
        x=delinquency["reporting_month"],
        y=-delinquency["recoveries"],
        name="Recoveries",
        marker_color="#3A7D44",
    )
    fig.add_scatter(
        x=delinquency["reporting_month"],
        y=delinquency["net_loss_trend_3m"],
        name="Net loss 3m avg",
        mode="lines+markers",
    )
    fig.update_layout(title="Losses (USD)", barmode="relative", height=360)
    st.plotly_chart(fig, width="stretch")
    seg = store.table("alert_inputs")
    dim = st.selectbox(
        "PAR30 heatmap by", ["partner_id", "geography", "area_type", "clinic_size_band", "partner_channel"]
    )
    heat = seg[seg["dimension"] == dim].pivot(index="group", columns="month", values="par30")
    fig = px.imshow(
        heat, color_continuous_scale="Reds", text_auto=".0%", aspect="auto", title=f"PAR30 by {dim}"
    )
    st.plotly_chart(fig, width="stretch")

# ---------------------------------------------------------------------------
# Model monitoring
# ---------------------------------------------------------------------------
with tabs[3]:
    m = store.monitoring_summary(month, top_segments=15)
    s = m["score"]
    c = st.columns(4)
    c[0].metric("Score PSI", f"{s['psi']:.3f}", s["drift_status"], delta_color="off")
    c[1].metric("KS statistic", f"{s['ks_statistic']:.3f}", f"p = {s['ks_pvalue']:.3f}", delta_color="off")
    c[2].metric("Mean score", f"{s['mean_score']:.3f}")
    c[3].metric("Approval vs baseline", pct(m["approval_rate"]), f"{m['approval_rate_change_pp']:+.1f} pts")
    a, b = st.columns(2)
    fa = store.table("fact_applications")
    base_months = months[: int(run["baseline_months"])]
    dist = pd.concat(
        [
            fa[fa["reporting_month"].isin(base_months)].assign(period="baseline"),
            fa[fa["reporting_month"] == month].assign(period=month),
        ]
    )
    fig = px.histogram(
        dist,
        x="score",
        color="period",
        histnorm="probability density",
        barmode="overlay",
        nbins=30,
        title=f"Score distribution: baseline ({m['baseline_period']}) vs {month}",
    )
    a.plotly_chart(fig, width="stretch")
    sm = store.table("score_monitoring")
    ss = store.table("segment_stability")
    seg_choice = b.selectbox(
        "Compare a segment's PSI", sorted(ss[ss["dimension"] == "partner_id"]["group"].unique()), index=4
    )
    seg_psi = ss[(ss["dimension"] == "partner_id") & (ss["group"] == seg_choice)]
    fig = go.Figure()
    fig.add_scatter(x=sm["reporting_month"], y=sm["psi"], name="Portfolio", mode="lines+markers")
    fig.add_scatter(
        x=seg_psi["reporting_month"], y=seg_psi["psi"], name=f"Partner {seg_choice}", mode="lines+markers"
    )
    fig.add_hline(y=0.10, line_dash="dash", line_color="orange", annotation_text="monitor")
    fig.add_hline(y=0.25, line_dash="dash", line_color="red", annotation_text="significant")
    fig.update_layout(title="Score PSI vs baseline", height=380)
    b.plotly_chart(fig, width="stretch")
    a, b = st.columns(2)
    a.markdown("**Feature drift**")
    a.dataframe(pd.DataFrame(m["feature_drift"]), hide_index=True, width="stretch")
    b.markdown("**Most-shifted segments**")
    b.dataframe(pd.DataFrame(m["segment_stability"]), hide_index=True, width="stretch")
    st.markdown("**Champion v1.0 vs challenger v2.0 (AUC on matured cohorts)**")
    cc = store.table("champion_challenger").dropna(subset=["auc_champion"])
    fig = px.line(
        cc.melt(id_vars="reporting_month", value_vars=["auc_champion", "auc_challenger"]),
        x="reporting_month",
        y="value",
        color="variable",
        markers=True,
    )
    fig.update_layout(height=320, yaxis_title="AUC")
    st.plotly_chart(fig, width="stretch")
    if m["champion_challenger"]:
        c2 = m["champion_challenger"]
        st.caption(
            f"Average AUC: champion {c2['avg_auc_champion']:.3f}, challenger {c2['avg_auc_challenger']:.3f} "
            f"over {c2['matured_cohorts']} cohorts. Decision agreement this month: {pct(c2['decision_agreement'])}."
        )

# ---------------------------------------------------------------------------
# Fairness
# ---------------------------------------------------------------------------
with tabs[4]:
    f = store.fairness_summary(month)
    st.info(
        f"Descriptive review of applications from {f['window_start']} to {month}. Red bars are groups whose "
        f"approval rate is below {f['ratio_threshold']:.0%} of the highest group (with at least "
        f"{f['min_group_size']} applications). A flag means *look closer*, not *bias found*."
    )
    dim = st.radio("Dimension", FAIRNESS_DIMENSIONS, horizontal=True)
    res = next(r for r in f["dimensions"] if r["dimension"] == dim)
    g = pd.DataFrame(res["groups"])
    g["status"] = g["flag"].map({True: "flagged", False: "ok"})
    a, b = st.columns(2)
    fig = px.bar(
        g,
        x="group",
        y="approval_rate",
        color="status",
        title="Approval rate",
        color_discrete_map={"flagged": "#C0392B", "ok": "#2F6690"},
    )
    fig.update_yaxes(tickformat=".0%")
    a.plotly_chart(fig, width="stretch")
    fig = px.bar(g, x="group", y="bad_rate_3m", title="Bad rate (DPD > 30 within 3 months, matured loans)")
    fig.update_yaxes(tickformat=".0%")
    b.plotly_chart(fig, width="stretch")
    st.dataframe(g.drop(columns="status"), hide_index=True, width="stretch")
    with st.expander("Limitations"):
        for x in FAIRNESS_LIMITATIONS:
            st.markdown(f"- {x}")

# ---------------------------------------------------------------------------
# Alerts
# ---------------------------------------------------------------------------
with tabs[5]:
    sev = st.multiselect("Severity", ["high", "medium", "low"], default=["high", "medium", "low"])
    shown = [a for a in alerts["alerts"] if a["severity"] in sev]
    st.write(f"**{len(shown)}** alerts in {month}")
    for a in shown:
        with st.expander(f"{SEV_ICON[a['severity']]} {a['rule']} — {a['scope']}"):
            st.write(a["message"])
            st.markdown(
                f"**Owner:** {a['owner']}  \n**Platform layer:** {a['layer']}  \n**Next step:** {a['next_step']}"
            )
    hist = store.table("alerts").groupby(["reporting_month", "severity"]).size().reset_index(name="alerts")
    fig = px.bar(
        hist,
        x="reporting_month",
        y="alerts",
        color="severity",
        title="Alert history",
        color_discrete_map={"high": "#C0392B", "medium": "#EE964B", "low": "#F4D35E"},
    )
    st.plotly_chart(fig, width="stretch")
    st.caption("Owners: " + "; ".join(f"`{k}` → {v['owner']}" for k, v in ALERT_OWNERS.items()))

# ---------------------------------------------------------------------------
# Data quality
# ---------------------------------------------------------------------------
with tabs[6]:
    v = store.table("validation_summary")
    st.markdown(
        "Every raw record is validated before any metric is calculated. Rejected records never reach the numbers above."
    )
    st.dataframe(v, hide_index=True, width="stretch")
    rej_path = get_settings().processed_dir / "rejected_records.csv"
    if rej_path.exists():
        st.markdown("**Rejected records (sample)**")
        st.dataframe(pd.read_csv(rej_path).head(50), hide_index=True, width="stretch")
    with st.expander("Metrics dictionary"):
        st.dataframe(pd.DataFrame([m.__dict__ for m in METRICS.values()]), hide_index=True, width="stretch")
