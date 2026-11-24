"""Backtest page: did stocks beat the S&P 500 after insider clusters?"""
import plotly.express as px
import streamlit as st

from radar.backtest import HORIZONS, load_results, summary

st.set_page_config(page_title="Backtest · Insider Cluster Radar", page_icon="📈", layout="wide")
st.title("📈 Backtest: did the clusters beat the market?")
st.caption("Each cluster is bought at the close of the first trading day after its last Form 4 "
           "was published, then compared with the S&P 500 (SPY) over exactly the same days. "
           "Run `python backtest.py` to refresh.")

df = load_results()
if df.empty:
    st.info("No backtest results yet. Run `python backtest.py` first.")
    st.stop()

horizon = st.radio("Holding period", HORIZONS, format_func=lambda h: f"{h} days", horizontal=True)
ret, spy, exc = f"ret_{horizon}", f"spy_{horizon}", f"excess_{horizon}"
measured = df.dropna(subset=[exc])
core = measured[measured["group"] != "likely IPO/offering"]

if measured.empty:
    st.warning(f"No cluster is {horizon} days old yet. Try a shorter holding period, "
               "or backfill more history.")
    st.stop()

c1, c2, c3, c4 = st.columns(4)
c1.metric("Clusters measured", len(core), help="Excludes likely IPOs/offerings")
c2.metric("Average return", f"{core[ret].mean():+.1%}" if len(core) else "–")
c3.metric("S&P 500, same days", f"{core[spy].mean():+.1%}" if len(core) else "–")
c4.metric("Beat the S&P 500", f"{(core[exc] > 0).mean():.0%}" if len(core) else "–")

if len(core) < 30:
    st.warning(f"Only {len(core)} clusters have a {horizon}-day result. With samples this small, "
               "one or two stocks can swing the averages: treat this as a first look, not proof.")

left, right = st.columns(2)
with left:
    table = summary(df, horizon)
    fig = px.bar(table, x="group", y="avg_excess", text="clusters",
                 labels={"group": "", "avg_excess": "Average return vs S&P 500", "clusters": "Clusters"},
                 title="Average return vs the S&P 500, by group")
    fig.update_traces(texttemplate="n=%{text}", textposition="outside")
    fig.update_yaxes(tickformat="+.0%", zeroline=True)
    st.plotly_chart(fig)
with right:
    fig2 = px.scatter(measured, x="score", y=exc, color="group", hover_name="ticker",
                      hover_data={ret: ":+.1%", spy: ":+.1%", exc: ":+.1%", "score": True, "group": False},
                      labels={"score": "Cluster score", exc: "Return vs S&P 500", "group": ""},
                      title="Does a higher score mean a better result?")
    fig2.add_hline(y=0, line_dash="dot")
    fig2.update_yaxes(tickformat="+.0%")
    st.plotly_chart(fig2)

st.subheader("Every measured cluster")
st.dataframe(
    measured.sort_values(exc, ascending=False)[
        ["ticker", "window_end", "entry_date", "n_insiders", "score", ret, spy, exc, "group"]],
    hide_index=True,
    column_config={
        "ticker": "Ticker",
        "window_end": st.column_config.DateColumn("Last buy", format="MMM D, YYYY"),
        "entry_date": st.column_config.DateColumn("Bought on", format="MMM D, YYYY"),
        "n_insiders": "Insiders",
        "score": st.column_config.NumberColumn("Score", format="%.0f"),
        ret: st.column_config.NumberColumn("Stock", format="percent"),
        spy: st.column_config.NumberColumn("S&P 500", format="percent"),
        exc: st.column_config.NumberColumn("Difference", format="percent"),
        "group": "Group",
    },
)
pending = df[df[exc].isna() & df["entry_date"].notna()]
if len(pending):
    st.caption(f"{len(pending)} more cluster(s) are still waiting for their {horizon}-day result.")

    