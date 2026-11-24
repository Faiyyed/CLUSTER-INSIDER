"""Insider Cluster Radar dashboard.   Run with:  streamlit run app.py"""
import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy import text

from radar.load import engine

st.set_page_config(page_title="Insider Cluster Radar", page_icon="📡", layout="wide")


# ---------- data (cached for 5 minutes so the page stays fast) ----------
@st.cache_data(ttl=300)
def load_clusters(days):
    return pd.read_sql(text("""
        SELECT c.issuer_cik, c.ticker, co.company_name, c.window_start, c.window_end,
               c.n_insiders, c.total_value::float AS total_value, c.score::float AS score,
               COALESCE(c.flag, '') AS flag, c.alerted
        FROM clusters c
        LEFT JOIN LATERAL (
            SELECT company_name FROM transactions t
            WHERE t.issuer_cik = c.issuer_cik LIMIT 1
        ) co ON TRUE
        WHERE c.window_end >= CURRENT_DATE - :days
        ORDER BY c.score DESC
    """), engine, params={"days": days}, parse_dates=["window_start", "window_end"])


@st.cache_data(ttl=300)
def load_buys(issuer_cik, start, end):
    return pd.read_sql(text("""
        SELECT t.trans_date, t.insider_name,
               COALESCE(NULLIF(t.officer_title, ''),
                        CASE WHEN t.is_director THEN 'Director' ELSE 'Officer' END) AS role,
               t.shares::float AS shares, t.price::float AS price, t.value::float AS value,
               t.is_10b5_1, f.xml_url AS filing
        FROM transactions t
        LEFT JOIN filings f ON f.accession_no = t.accession_no
        WHERE t.issuer_cik = :cik AND t.trans_code = 'P'
          AND t.trans_date BETWEEN :start AND :end
        ORDER BY t.trans_date, t.value DESC
    """), engine, params={"cik": issuer_cik, "start": start, "end": end},
        parse_dates=["trans_date"])


# ---------- sidebar filters ----------
st.sidebar.header("Filters")
days = st.sidebar.slider("Clusters ending in the last N days", 7, 180, 60,)
min_score = st.sidebar.slider("Minimum score", 0, 100, 40)
min_insiders = st.sidebar.slider("Minimum insiders", 3, 10, 3)
hide_offerings = st.sidebar.checkbox("Hide likely IPOs / offerings", value=True)
search = st.sidebar.text_input("Ticker or company contains").strip().lower()

clusters = load_clusters(days)
view = clusters[(clusters["score"] >= min_score) & (clusters["n_insiders"] >= min_insiders)]
if hide_offerings:
    view = view[~view["flag"].str.startswith("possible")]
if search:
    hay = (view["ticker"].fillna("") + " " + view["company_name"].fillna("")).str.lower()
    view = view[hay.str.contains(search, regex=False)]

# ---------- header + summary ----------
st.title("📡 Insider Cluster Radar")
st.caption("Companies where 3+ officers or directors bought their own stock on the open "
           "market within 14 days. Source: SEC Form 4 filings (transaction code P).")

if clusters.empty:
    st.info("No clusters saved yet. Run `python detect_clusters.py` first.")
    st.stop()

c1, c2, c3, c4 = st.columns(4)
c1.metric("Clusters Shown", len(view))
total = view["total_value"].sum()
c2.metric("Total Bought", f"${total / 1e9:.1f}B" if total >= 1e9 else f"${total / 1e6:.1f}M")
c3.metric("Top Score", f"{view['score'].max():.0f}" if len(view) else "–")
c4.metric("Latest Buying", view["window_end"].max().strftime("%b %d") if len(view) else "–")

if view.empty:
    st.warning("No clusters match these filters. Try lowering the minimum score.")
    st.stop()

# ---------- cluster table (click a row to look inside) ----------
st.subheader("Clusters")
st.caption("Click a row to look inside that cluster.")
short_notes = {
    "possible offering/IPO": "⚠️ likely IPO/offering",
    "many insiders: check for company program": "⚠️ many insiders",
}
table = view.assign(flag=view["flag"].replace(short_notes))
event = st.dataframe(
    table[["ticker", "company_name", "window_start", "window_end",
           "n_insiders", "total_value", "score", "flag"]],
    hide_index=True,
    on_select="rerun",
    selection_mode="single-row",
    key="cluster_table",
    column_config={
        "ticker": "Ticker",
        "company_name": st.column_config.TextColumn("Company", width="medium"),
        "window_start": st.column_config.DateColumn("First buy", format="MMM D, YYYY"),
        "window_end": st.column_config.DateColumn("Last buy", format="MMM D, YYYY"),
        "n_insiders": st.column_config.NumberColumn("Insiders"),
        "total_value": st.column_config.NumberColumn("Total $", format="$%,.0f"),
        "score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%.0f"),
        "flag": st.column_config.TextColumn("Note", width="medium"),
    },
)

# ---------- drill-down ----------
picked = event.selection.rows
sel = view.iloc[picked[0] if picked else 0]  # nothing clicked yet: show the top cluster
st.subheader(f"Inside the cluster: {sel['ticker']} · {sel['company_name']}")
st.caption(f"{sel['window_start']:%b %d} – {sel['window_end']:%b %d, %Y} · "
           f"{sel['n_insiders']} insiders · score {sel['score']:.0f}")

buys = load_buys(sel["issuer_cik"], sel["window_start"].date(), sel["window_end"].date())
if sel["flag"]:
    st.warning(f"Note: {sel['flag']}")

left, right = st.columns([3, 2])
with left:
    # same-day lots by one person = one dot (matches how the detector counts buys)
    per_day = buys.groupby(["trans_date", "insider_name", "role"], as_index=False).agg(
        shares=("shares", "sum"), value=("value", "sum"))
    per_day["price"] = per_day["value"] / per_day["shares"]
    fig = px.scatter(
        per_day, x="trans_date", y="value", color="insider_name", size="value",
        hover_data={"role": True, "shares": ":,.0f", "price": ":$.2f", "value": ":$,.0f"},
        labels={"trans_date": "Date", "value": "Purchase value ($)", "insider_name": "Insider"},
        title=f"{sel['ticker']}: who bought, when, and how much",
    )
    fig.update_layout(legend_title_text="", height=420)
    st.plotly_chart(fig)
with right:
    per_person = (buys.groupby(["insider_name", "role"], as_index=False)["value"].sum()
                      .sort_values("value", ascending=False))
    st.markdown("**Total per insider**")
    st.dataframe(per_person, hide_index=True, column_config={
        "insider_name": "Insider", "role": "Role",
        "value": st.column_config.NumberColumn("Total $", format="$%,.0f"),
    })

st.markdown("**Every purchase in this cluster**")
st.dataframe(buys, hide_index=True, column_config={
    "trans_date": st.column_config.DateColumn("Date", format="MMM D, YYYY"),
    "insider_name": "Insider", "role": "Role",
    "shares": st.column_config.NumberColumn("Shares", format="%,.0f"),
    "price": st.column_config.NumberColumn("Price", format="$%.2f"),
    "value": st.column_config.NumberColumn("Value", format="$%,.0f"),
    "is_10b5_1": "10b5-1 plan",
    "filing": st.column_config.LinkColumn("SEC filing", display_text="open"),
})
