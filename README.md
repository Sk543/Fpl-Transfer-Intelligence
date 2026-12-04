# FPL Transfer Intelligence — checked MVP

A Python + Streamlit app that reads public Fantasy Premier League data, scores players and suggests one-player transfers. It now includes an optional **Gemini-powered AI analyst with model-selected Python tools** (requires an API key). Transfer scores remain rule-based comparisons, not predicted FPL points.

## What the app does

- Retrieves current FPL player stats and fixture difficulty via `bootstrap-static/` and `fixtures/`.
- Displays player ratings for the next 1, 3, or 5 GWs.
- Loads the most recent publicly released squad for manager IDs **5622852 (Sahil)**, **5629219 (Sami)**, and **5637758 (Ayesha)**; also supports other IDs.
- Allows manual changes to the squad if transfers occurred after the last locked GW.
- Suggests one-for-one transfers with same-position, max-three-per-club and approximate price limits.
- Exports rankings, transfer suggestions and timestamped recommendation CSVs (manager, GW, horizon, risk, bank, squad IDs, source, heuristic version).
- Includes a clearly marked **fictional demo mode** so you can inspect the interface without FPL API access.
- Has an optional AI analyst tab. Gemini can choose from four read-only tools: inspect a squad, compare transfer ideas, rank players or look up player details. The model does not place transfers and needs a Gemini API key.

**Important:** Public FPL picks may not show transfers made after the previous deadline. Bank defaults were transcribed from screenshots on 4 December 2026; **verify current bank values and full squad before trusting any analysis.** The app does not know the actual selling prices, transfer hits, chips, captains, confirmed lineups or injury details beyond basic FPL fields. Always cross-check with the official Transfers page.

## Quickest way to put it online (Windows laptop)

1. Extract ZIP to a folder.
2. Open https://github.com/new ; create a public repository called `fpl-transfer-intelligence`.
3. Click **uploading an existing file** or **Add file → Upload files**. From *inside the extracted project folder*, upload `app.py`, `fpl_core.py`, `demo_data.py`, `requirements.txt`, and `README.md` into the root of the repo. Optional: also upload `tests/` and `.gitignore`.
4. Commit the files.
5. Open https://share.streamlit.io , sign in with GitHub and deploy the repository with main file `app.py`.
6. Test **Demo mode** first. Disable Demo mode to test the live API and each manager ID; make sure each displays 15 correct players and recommendations.
7. For every manager, verify the bank balance, manually correct transfers made since the previous deadline, then download the **timestamped** CSV before the next GW deadline. Save those CSVs, and preferably commit them to GitHub for a public revision timestamp. Check privacy before sharing personal manager details.

Streamlit Community Cloud can reach the FPL API only if the service allows the connection; this cannot be guaranteed from this packaged project.

## AI analyst setup

1. Open the live app and select **AI analyst**.
2. Create a Gemini API key at https://aistudio.google.com/apikey . Google may offer limited free-tier usage; check your own account's quota and billing settings.
3. Paste the key into the app's **password** field (not GitHub or chat) and ask a question about your selected FPL squad.
4. Under the answer, check the **Data tools used** line. A real tool call should appear (e.g. `find_transfers`).
5. Optional for the owner: set `GEMINI_API_KEY` in **Streamlit Community Cloud → app settings → Secrets** to let the server call Gemini without a visitor entering their own key. Review rate limits and key security first.

The model service is external to FPL and the app. API availability depends on Google's quota and account settings. The implementation has passed mocked tests, but **the actual live Gemini call must be tested with a valid key** before claiming the AI feature is working end to end.

## Local run (optional)

Python 3.10+ required.

```powershell
cd FPL_Transfer_Intelligence_Checked
py -m pip install -r requirements.txt
py -m streamlit run app.py
```

Then open the local URL Streamlit prints (usually http://localhost:8501).

## Run automated tests

```powershell
py -m unittest discover -s tests -v
```

Tests cover squad counts, position/club/price restrictions, rating calculations, API errors, snapshot exports, and mocked full-app UI paths. The live FPL API and actual deployed Streamlit session **have not** been verified by these offline tests.

## Claims for CV

Once **your deployed live app** actually works, you may accurately state:

> Built a Python/Streamlit FPL analytics application using public API data to rank players and evaluate transfer options subject to squad and budget constraints; implemented repeatable tests and timestamped recommendation exports for future evaluation.

Do not claim the model outperforms FPL Review until a fair, prospective comparison produces evidence. The optional tool-calling integration is implemented; confirm it works with a live Gemini key before describing it as an operational AI agent.
