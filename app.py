"""FPL Transfer Intelligence — Streamlit application.
Run: streamlit run app.py
"""
import pandas as pd
import streamlit as st

from demo_data import make_demo
from fpl_core import (FPLError, load_live_data, load_team_picks, make_player_rows,
                      recommend_transfers, validate_squad, prediction_snapshot)

TEAM_PRESETS = {
    "Sahil — 1st Again": (5622852, 0.4),
    "Sami — >": (5629219, 0.3),
    "Ayesha — Lonely at the Top": (5637758, 0.1),
}

st.set_page_config(page_title="FPL Transfer Intelligence", page_icon="⚽", layout="wide")
st.markdown("""
<style>
.block-container {padding-top: 1.75rem; max-width: 1270px;}
[data-testid="stMetric"] {background: #18263413; border: 1px solid #929fb73c; padding: 12px; border-radius: 10px;}
h1 {letter-spacing:-0.04em;}
</style>
""", unsafe_allow_html=True)

st.title("⚽ FPL Transfer Intelligence")
st.caption("Live FPL analytics • transparent transfer ratings • read-only and independent fan project")

with st.sidebar:
    st.header("Settings")
    demo = st.toggle("Demo mode (fictional data)", value=False,
                     help="Use offline, fictional players if the FPL API is blocked.")
    selected_team = st.selectbox("FPL manager", list(TEAM_PRESETS) + ["Other manager ID"])
    if selected_team == "Other manager ID":
        team_id = st.number_input("Manager ID", min_value=1, value=5622852, step=1)
        bank_default = 0.0
    else:
        team_id, bank_default = TEAM_PRESETS[selected_team]
    st.caption("Preset bank values are from 4 Dec screenshots; check yours before using.")
    horizon = st.segmented_control("Fixtures to consider", options=[1, 3, 5], default=3,
                                   format_func=lambda v: f"{v} GW")
    risk = st.select_slider("Risk approach", options=["Safe", "Balanced", "Aggressive"], value="Balanced")
    bank_m = st.number_input("Bank balance (£m)", min_value=0.0, max_value=50.0,
                             value=bank_default, step=0.1, format="%.1f", key=f"bank_{team_id}",
                             help="Enter your CURRENT bank balance from FPL, not last week's balance.")
    st.caption("No login or FPL password needed. No transfers are submitted.")

@st.cache_data(ttl=900, show_spinner="Fetching fresh FPL data…")
def get_data():
    return load_live_data()

@st.cache_data(ttl=900, show_spinner=False)
def get_picks(entry_id, b):
    return load_team_picks(entry_id, b)

if demo:
    bootstrap, fixtures, demo_squad = make_demo()
    st.warning("DEMO MODE: All players, clubs, fixtures and recommendations are fictional. Do not put demo results on your CV as live FPL analysis.")
else:
    try:
        bootstrap, fixtures = get_data()
    except FPLError as exc:
        st.error("Could not load live Fantasy Premier League data. The service might be unavailable or blocking requests.")
        st.code(str(exc))
        st.info("Switch on **Demo mode** in the sidebar to verify the app's calculations and interface while offline.")
        st.stop()

rows, start_gw = make_player_rows(bootstrap, fixtures, horizon)
df = pd.DataFrame(rows)
if df.empty:
    st.error("No player data was returned.")
    st.stop()

st.caption(f"Analysing gameweeks **{start_gw}–{min(38, start_gw + horizon - 1)}**. Ratings are heuristic comparisons, **not statistically calibrated expected points**.")
c1, c2, c3, c4 = st.columns(4)
c1.metric("Players", f"{len(rows):,}")
c2.metric("Clubs", len(bootstrap.get("teams", [])))
c3.metric("Upcoming GW", start_gw)
c4.metric("Horizon", f"{horizon} GW")

rankings_tab, transfers_tab, method_tab = st.tabs(["📈 Player rankings", "🔁 My transfer options", "🧠 How it works"])
with rankings_tab:
    a, b, c = st.columns([1, 1, 2])
    position = a.selectbox("Position", ["All"] + ["Goalkeeper", "Defender", "Midfielder", "Forward"])
    clubs = sorted(df["Club"].unique())
    club = b.selectbox("Club", ["All"] + clubs)
    search = c.text_input("Find player", "", placeholder="Search by name")
    filtered = df.copy()
    if position != "All":
        filtered = filtered[filtered["Position"] == position]
    if club != "All":
        filtered = filtered[filtered["Club"] == club]
    if search:
        filtered = filtered[filtered["Player"].str.contains(search, case=False, regex=False)]
    filtered = filtered.sort_values("Rating", ascending=False)
    display_cols = ["Player", "Club", "Position", "Price (£m)", "Form", "PPG", "Minutes", "Avg FDR", "Rating", "Fixtures"]
    st.dataframe(filtered[display_cols], hide_index=True, use_container_width=True)
    st.download_button("Download player rankings (CSV)", filtered[display_cols].to_csv(index=False),
                       file_name="fpl_player_rankings.csv", mime="text/csv")

with transfers_tab:
    squad_source = "fictional_demo"
    if demo:
        squad_ids = demo_squad
        st.info("Fictional sample 15-player squad loaded. Your team ID is ignored in demo mode.")
    else:
        try:
            picks, pick_gw = get_picks(int(team_id), bootstrap)
            original_ids = {int(x["element"]) for x in picks["picks"]}
            st.info(f"Loaded public squad from **GW{pick_gw}**. It may not reflect transfers made since that deadline.")
            historical_bank = picks.get("entry_history", {}).get("bank") or 0
            if historical_bank:
                st.caption(f"Bank at that GW deadline was approximately £{float(historical_bank)/10:.1f}m. Set your **current** bank manually in the sidebar.")
            by_id = {p["id"]: p for p in rows}
            with st.expander("Made transfers since that GW? Correct the current squad here"):
                st.caption("Remove outgoing players and add incoming players. Keep 15 total: 2 GK, 5 DEF, 5 MID, 3 FWD. This only changes the app's analysis, not your real FPL team.")
                selected = st.multiselect(
                    "Current squad", options=sorted(by_id), default=sorted(original_ids & set(by_id)),
                    format_func=lambda pid: (f"{by_id[pid]['Player']} • {by_id[pid]['Club']} • "
                                             f"{by_id[pid]['Position']} • £{by_id[pid]['Price (£m)']:.1f}m"),
                    key=f"squad_{team_id}_{pick_gw}",
                )
            squad_ids = set(selected)
            squad_source = f"manual_correction_from_GW{pick_gw}" if squad_ids != original_ids else f"public_GW{pick_gw}"
            if squad_ids != original_ids:
                st.warning("Manual squad changes applied. Verify all 15 players and the bank value against your current Transfers page.")
        except FPLError as exc:
            squad_ids = set()
            st.error(f"Couldn't load your public team ID {team_id}: {exc}")
            st.info("You can still use the player rankings, or turn on demo mode to test the recommendation engine.")

    if squad_ids:
        problems = validate_squad(rows, squad_ids)
        if problems:
            st.error("Please correct your squad before generating recommendations: " + " ".join(problems))
            st.stop()
        team_df = df[df["id"].isin(squad_ids)].copy().sort_values(["Position", "Rating"])
        st.subheader("Your squad")
        st.dataframe(team_df[["Player", "Club", "Position", "Price (£m)", "Rating", "Fixtures"]],
                     hide_index=True, use_container_width=True)
        suggestions = recommend_transfers(rows, squad_ids, float(bank_m), risk)
        st.subheader("Highest-rated one-transfer swaps")
        if suggestions:
            best = suggestions[0]
            st.success(
                f"Top rated swap: **{best['Sell']} → {best['Buy']}** "
                f"({best['Buy club']}). Rating change: **+{best['Rating improvement']:.2f}** "
                f"over {horizon} GW. Approx. price change: "
                f"**£{best['Approx cost change (£m)']:+.1f}m**."
            )
            st.caption(
                f"Why: **{best['Buy']}** has a {best['Buy rating']:.2f} rating versus "
                f"{best['Sell rating']:.2f} for **{best['Sell']}** in the selected window. "
                f"Fixtures: {best['Upcoming fixtures']}. This is a rule-based explanation, not AI-generated."
            )
            sd = pd.DataFrame(suggestions)
            st.dataframe(sd, hide_index=True, use_container_width=True)
            st.download_button("Download transfer suggestions (CSV)", sd.to_csv(index=False),
                               file_name="fpl_transfer_suggestions.csv", mime="text/csv")
        else:
            st.warning("No positive-rating transfers met the current risk, price and club limits. Try a different horizon or risk profile.")
        record = prediction_snapshot(suggestions, int(team_id), selected_team if not demo else "Demo",
                                     start_gw, horizon, risk, float(bank_m), squad_source,
                                     squad_ids=squad_ids)
        record_csv = pd.DataFrame(record).to_csv(index=False)
        st.download_button(
            "📥 Save timestamped recommendations for evaluation (CSV)", record_csv,
            file_name=f"fpl_predictions_{team_id}_GW{start_gw}_{horizon}GW.csv", mime="text/csv")
        st.caption("Save this CSV **before the gameweek deadline** if you want proof of a genuine pre-match recommendation. CSV timestamps are generated by this app, not independently certified.")
        st.warning("**Budget caveat:** public team picks don't reveal your exact current selling prices. The app approximates them using listed prices. Verify each transfer's real affordability in FPL before acting. Club quotas and same-position swaps are checked; free-transfer counts and points hits are NOT modelled.")

with method_tab:
    st.markdown("""
    **Data source:** Fantasy Premier League's read-only public JSON endpoints:
    `bootstrap-static/`, `fixtures/` and `entry/{id}/event/{gw}/picks/`.

    **Heuristic:** 60% recent form + 40% season points-per-game, adjusted for fixture difficulty,
    minutes played, reported player availability and number of upcoming fixtures. Scores are **relative
    ratings**, not independently verified expected FPL points.

    **Transfer analysis:** compare each player in the latest publicly visible squad with all alternative
    players in the **same position**. Discard replacements if they breach the three-per-club limit or
    exceed the approximate budget. Apply the chosen risk filter, then rank by increase in rating.

    **Risk levels:** Safe requires at least 450 played minutes and 75% next-round availability;
    Balanced requires 180 minutes and 50%; Aggressive relaxes both. These are simple filters,
    not calibrated risk models. Unavailable players are excluded.

    **Limitations:** There is no AI/LLM integration in this first version. Public picks usually reflect
    the most recently locked gameweek, so manual edits might be necessary. The app does not know exact
    selling values, hits, chips, predicted lineups, or injuries beyond FPL's published player fields.
    It doesn't execute FPL transfers. API access can change or be blocked. CSV timestamps are not
    tamper-proof and do not demonstrate predictive success before results are available.
    """)
    st.caption("Portfolio project. Not affiliated with the Premier League or Fantasy Premier League.")
