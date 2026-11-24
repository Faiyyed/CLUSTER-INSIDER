"""Backtest page: did stocks beat the market after insider clusters?"""
import plotly.express as px
import streamlit as st

from radar.backtest import BENCH_NAMES, HORIZONS, load_results, summary

st.set_page_config(page_title="Backtest · Insider Cluster Radar", page_icon="📈", layout="wide")
st.title("📈 Backtest: did the clusters beat the market?")
st.caption("Each cluster is bought at the close of the first trading day after its last Form 4 "
           "was published, then compared with the market over exactly the same days. "
           "Run `python backtest.py` to refresh.")

df = load_results()
if df.empty:
    st.info("No backtest results yet. Run `python backtest.py` first.")
    st.stop()

a, b = st.columns(2)
horizon = a.radio("Holding period", HORIZONS, format_func=lambda h: f"{h} days", horizontal=True)
bench = b.radio("Compare with", ["iwm", "spy"], format_func=BENCH_NAMES.get, horizontal=True,
                help="Most cluster stocks are small companies, so small caps (IWM) is the fairer test.")
ret, mkt, exc = f"ret_{horizon}", f"{bench}_{horizon}", f"excess_{bench}_{horizon}"
measured = df.dropna(subset=[exc])
core = measured[measured["group"] != "likely IPO/offering"]

if measured.empty:
    st.warning(f"No results for {horizon} days vs {BENCH_NAMES[bench]} yet. "
               "If you just added IWM, run `python backtest.py` again.")
    st.stop()

table = summary(df, horizon, bench)
overall = table[table["group"] == "all except IPOs"]
c1, c2, c3, c4 = st.columns(4)
c1.metric("Clusters measured", len(core), help="Excludes likely IPOs/offerings")
c2.metric("Average vs market", f"{core[exc].mean():+.1%}" if len(core) else "–")
if len(overall) and overall["ci_low"].notna().all():
    o = overall.iloc[0]
    c3.metric("95% range", f"{o['ci_low']:+.0%} to {o['ci_high']:+.0%}")
c4.metric("Beat the market", f"{(core[exc] > 0).mean():.0%}" if len(core) else "–")

st.info("**How to read the 95% range:** if it includes 0%, the difference could be luck. "
        "This page makes about 30 comparisons, so one or two will look 'real' by chance: "
        "trust a result only if it holds across holding periods and benchmarks.")

left, right = st.columns(2)
with left:
    plot = table.dropna(subset=["ci_low"]).copy()
    plot["up"] = plot["ci_high"] - plot["avg_excess"]
    plot["down"] = plot["avg_excess"] - plot["ci_low"]
    fig = px.bar(plot, x="group", y="avg_excess", error_y="up", error_y_minus="down",
                 hover_data={"clusters": True, "verdict": True, "up": False, "down": False},
                 labels={"group": "", "avg_excess": f"Average vs {BENCH_NAMES[bench]}"},
                 title="Average vs the market, with 95% range")
    fig.add_hline(y=0, line_dash="dot")
    fig.update_yaxes(tickformat="+.0%")
    st.plotly_chart(fig)
with right:
    fig2 = px.scatter(measured, x="score", y=exc, color="group", hover_name="ticker",
                      hover_data={ret: ":+.1%", mkt: ":+.1%", exc: ":+.1%", "group": False},
                      labels={"score": "Cluster score", exc: "Return vs market", "group": ""},
                      title="Does a higher score mean a better result?")
    fig2.add_hline(y=0, line_dash="dot")
    fig2.update_yaxes(tickformat="+.0%")
    st.plotly_chart(fig2)

st.subheader("By group")
st.dataframe(table, hide_index=True, column_config={
    "group": "Group", "clusters": st.column_config.NumberColumn("Clusters", format="%d"),
    "avg_return": st.column_config.NumberColumn("Avg stock", format="percent"),
    "avg_bench": st.column_config.NumberColumn("Avg market", format="percent"),
    "avg_excess": st.column_config.NumberColumn("Avg difference", format="percent"),
    "ci_low": st.column_config.NumberColumn("95% range from", format="percent"),
    "ci_high": st.column_config.NumberColumn("95% range to", format="percent"),
    "median_excess": st.column_config.NumberColumn("Median difference", format="percent"),
    "beat": st.column_config.NumberColumn("Beat market", format="percent"),
    "verdict": "Verdict",
})

st.subheader("Every measured cluster")
st.dataframe(
    measured.sort_values(exc, ascending=False)[
        ["ticker", "window_end", "entry_date", "n_insiders", "score", ret, mkt, exc, "group"]],
    hide_index=True,
    column_config={
        "ticker": "Ticker",
        "window_end": st.column_config.DateColumn("Last buy", format="MMM D, YYYY"),
        "entry_date": st.column_config.DateColumn("Bought on", format="MMM D, YYYY"),
        "n_insiders": "Insiders",
        "score": st.column_config.NumberColumn("Score", format="%.0f"),
        ret: st.column_config.NumberColumn("Stock", format="percent"),
        mkt: st.column_config.NumberColumn("Market", format="percent"),
        exc: st.column_config.NumberColumn("Difference", format="percent"),
        "group": "Group",
    },
)
pending = df[df[exc].isna() & df["entry_date"].notna()]
if len(pending):
    st.caption(f"{len(pending)} more cluster(s) are still waiting for their {horizon}-day result.")

    