"""FPL Transfer Intelligence — Streamlit application.
Run: streamlit run app.py
"""
import pandas as pd
import streamlit as st

from demo_data import make_demo
from ai_agent import answer_question, AIError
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
st.caption("Live FPL data • player rankings • transfer ideas. No transfers are made.")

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
    st.caption("These bank balances are from 4 Dec. Update yours if they have changed.")
    horizon = st.segmented_control("Gameweeks to look at", options=[1, 3, 5], default=3,
                                   format_func=lambda v: f"{v} GW")
    risk = st.select_slider("Transfer style", options=["Safe", "Balanced", "Aggressive"], value="Balanced")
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

st.caption(f"Looking at GW**{start_gw}–{min(38, start_gw + horizon - 1)}**. Scores help compare players; **they are not predicted FPL points**.")
c1, c2, c3, c4 = st.columns(4)
c1.metric("Players", f"{len(rows):,}")
c2.metric("Clubs", len(bootstrap.get("teams", [])))
c3.metric("Next GW", start_gw)
c4.metric("Gameweeks", f"{horizon} GW")

rankings_tab, transfers_tab, ai_tab, method_tab = st.tabs(["📈 Player rankings", "🔁 Transfer ideas", "🤖 AI analyst", "📝 How it works"])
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
        st.subheader("Best one-player transfers")
        if suggestions:
            best = suggestions[0]
            st.success(
                f"Top suggestion: **{best['Sell']} → {best['Buy']}** "
                f"({best['Buy club']}). Score improvement: **+{best['Rating improvement']:.2f}** "
                f"over {horizon} GW. Price difference: "
                f"**£{best['Approx cost change (£m)']:+.1f}m**."
            )
            st.caption(
                f"Why this came top: **{best['Buy']}** scored {best['Buy rating']:.2f}, compared with "
                f"{best['Sell rating']:.2f} for **{best['Sell']}**. "
                f"Next fixtures: {best['Upcoming fixtures']}. These are scores from my rules, not AI predictions."
            )
            sd = pd.DataFrame(suggestions)
            st.dataframe(sd, hide_index=True, use_container_width=True)
            st.download_button("Download transfer suggestions (CSV)", sd.to_csv(index=False),
                               file_name="fpl_transfer_suggestions.csv", mime="text/csv")
        else:
            st.warning("No transfers improved the score within your budget and team limits. Try another gameweek range or transfer style.")
        record = prediction_snapshot(suggestions, int(team_id), selected_team if not demo else "Demo",
                                     start_gw, horizon, risk, float(bank_m), squad_source,
                                     squad_ids=squad_ids)
        record_csv = pd.DataFrame(record).to_csv(index=False)
        st.download_button(
            "📥 Save recommendations with date and time (CSV)", record_csv,
            file_name=f"fpl_predictions_{team_id}_GW{start_gw}_{horizon}GW.csv", mime="text/csv")
        st.caption("Save this before the gameweek deadline to show what the app suggested at the time. The file includes a timestamp, but it can still be edited.")
        st.warning("**Check prices before transferring:** FPL doesn't show your exact selling prices publicly, so this app uses listed prices. It checks positions and the three-per-club rule, but not free transfers or points hits.")

with ai_tab:
    st.subheader("Ask the AI analyst")
    st.markdown("Ask about your FPL squad, player form or possible transfers. The AI checks this app's real data using Python tools.")
    st.caption("This feature uses a language model and read-only tools. It cannot make FPL transfers, and it can still make mistakes.")
    st.markdown("[Get your Gemini API key from Google AI Studio](https://aistudio.google.com/apikey). Free usage may be available within Google's limits. Never put a key on GitHub.")
    try:
        saved_key = st.secrets.get("GEMINI_API_KEY", "")
    except Exception:
        saved_key = ""
    with st.form("ai_form"):
        entered_key = st.text_input("Gemini API key", type="password",
                                    help="Only the app server sends this key to Google's API. Don't share it in chat.") if not saved_key else ""
        question = st.text_area("Ask about your selected team",
                                "Which transfer should I consider over the next three gameweeks, and why?", height=90)
        ask = st.form_submit_button("Ask AI")
    if ask:
        if not squad_ids or validate_squad(rows, squad_ids):
            st.error("Check your 15-player squad in Transfer ideas first.")
        else:
            with st.spinner("Checking FPL data..."):
                try:
                    answer, used = answer_question(question, saved_key or entered_key, rows, squad_ids,
                                                   float(bank_m), risk, start_gw, horizon)
                    st.markdown(answer)
                    if used:
                        st.caption("Data tools used: " + ", ".join(used) + ". No transfers were made.")
                except AIError as exc:
                    st.error(str(exc))
    st.info("No API key? The normal player rankings and transfer recommendations still work.")

with method_tab:
    st.markdown("""
    **Where the data comes from**

    The app reads public Fantasy Premier League player, fixture and squad data.
    You don't need to log in.

    **How players are scored**

    I combine recent form (60%) with points per game this season (40%).
    I also take account of the next fixtures, minutes played and player availability.
    A higher score means this app prefers that player. **It isn't a prediction of exact FPL points.**
    Fixture difficulty (FDR) is FPL's own measure of how tough a match looks.

    **How transfers are picked**

    The app checks possible replacements in the same position, removes options
    that look too expensive or would break the three-per-club rule, and then
    shows the swaps that improve the score most.

    **Transfer styles**

    Safe favours regular starters who are likely to be available.
    Balanced gives you more choices. Aggressive allows riskier options.
    These are simple cut-offs, not guarantees.

    **What it can't do yet**

    There's no AI agent or chatbot in this version. It also doesn't know your
    exact selling prices, free transfers, points hits, or every injury update.
    Your publicly visible squad may be a gameweek behind, so check it before using
    the suggestions. No transfers are made automatically.

    The saved CSV records what the app recommended, but results over several
    gameweeks are needed to judge whether the suggestions are any good.
    """)
    st.caption("Portfolio project. Not affiliated with the Premier League or Fantasy Premier League.")
