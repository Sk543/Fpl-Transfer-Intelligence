"""Read-only AI analyst with model-selected FPL tools."""
from __future__ import annotations
from typing import Any
import requests
from fpl_core import recommend_transfers

MODEL = "gemini-3.5-flash-lite"
API_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"

TOOLS = [
    {"name":"get_my_squad", "description":"Show the selected FPL manager's squad, bank and gameweek.",
     "parameters":{"type":"OBJECT","properties":{}}},
    {"name":"find_transfers", "description":"Use the app's Python recommendation engine to find feasible one-player transfers. Scores are NOT predicted points.",
     "parameters":{"type":"OBJECT","properties":{"limit":{"type":"INTEGER","description":"Number of results (1 to 8)"}}}},
    {"name":"top_players","description":"Rank players by position, showing prices, form, score and next fixtures.",
     "parameters":{"type":"OBJECT","properties":{"position":{"type":"STRING","description":"All, Goalkeeper, Defender, Midfielder, Forward"},"limit":{"type":"INTEGER","description":"Number (1 to 8)"}}}},
    {"name":"player_details","description":"Look up the latest FPL data for a player.",
     "parameters":{"type":"OBJECT","properties":{"name":{"type":"STRING","description":"Surname or part of player name"}},"required":["name"]}}
]
SYSTEM = """You are a cautious, useful FPL assistant. Use read-only Python tools before speaking about actual players, squads, recommendations or prices. Only assert player facts from tool outputs. The Python score is relative and is NOT a predicted fantasy points figure. Public picks can be out of date; selling prices are approximate. Keep answers natural, short and grounded. Do not invent injuries, transfer results, or model accuracy. Do not claim this app has a trained forecasting model or can place transfers. Say when data is missing. Avoid unnecessary jargon."""

class AIError(Exception):
    pass

def _limited(value:Any, default:int=5)->int:
    try: return max(1,min(8,int(value)))
    except (TypeError,ValueError,OverflowError): return default

def execute_tool(name:str, args:dict, rows:list[dict], squad_ids:set[int],
                 bank_m:float,risk:str,gw:int,horizon:int)->dict:
    """Only four known read-only tools; no account actions or arbitrary code."""
    args=args if isinstance(args,dict) else {}
    if name=="get_my_squad":
        return {"gameweek":gw,"horizon":horizon,"bank_m":bank_m,"transfer_style":risk,
                "squad":[{"name":p["Player"],"club":p["Club"],"position":p["Position"],
                          "price_m":p["Price (£m)"],"score":p["Rating"]}
                         for p in rows if p["id"] in squad_ids],
                "caution":"Public picks may lag transfers, and selling prices aren't known."}
    if name=="find_transfers":
        suggestions=recommend_transfers(rows,squad_ids,bank_m,risk,
                                        max_results=_limited(args.get("limit")))
        cols=("Sell","Buy","Buy club","Position","Buy price (£m)","Approx cost change (£m)","Rating improvement","Upcoming fixtures")
        return {"transfers":[{k:s[k] for k in cols} for s in suggestions],
                "caution":"Scores aren't predicted points. Selling prices and points hits need checking."}
    if name=="top_players":
        position=str(args.get("position","All"))
        if position not in ("All","Goalkeeper","Defender","Midfielder","Forward"):
            return {"error":"Choose All, Goalkeeper, Defender, Midfielder or Forward."}
        candidates=(p for p in rows if (position=="All" or p["Position"]==position)
                    and p["Status"] in ("a","d"))
        top=sorted(candidates,key=lambda p:p["Rating"],reverse=True)[:_limited(args.get("limit"))]
        return {"players":[{"name":p["Player"],"club":p["Club"],"position":p["Position"],
                            "price_m":p["Price (£m)"],"form":p["Form"],"ppg":p["PPG"],
                            "score":p["Rating"],"fixtures":p["Fixtures"]} for p in top]}
    if name=="player_details":
        query=str(args.get("name","")).strip().lower()[:60]
        if len(query)<2: return {"error":"Provide at least two characters."}
        top=[p for p in rows if query in p["Player"].lower()][:8]
        return {"matches":[{"name":p["Player"],"club":p["Club"],"price_m":p["Price (£m)"],
                            "form":p["Form"],"ppg":p["PPG"],"minutes":p["Minutes"],
                            "availability_pct":p["Availability (%)"],"score":p["Rating"],
                            "fixtures":p["Fixtures"]} for p in top]}
    return {"error":"Tool not available"}

def _call_api(api_key:str, contents:list[dict])->dict:
    try:
        response=requests.post(
            API_URL,headers={"x-goog-api-key":api_key,"Content-Type":"application/json"},
            json={"systemInstruction":{"parts":[{"text":SYSTEM}]},"contents":contents,
                  "tools":[{"functionDeclarations":TOOLS}],
                  "generationConfig":{"temperature":0.2,"maxOutputTokens":850}},
            timeout=32)
        if response.status_code!=200:
            msg=""
            if response.headers.get("content-type","").startswith("application/json"):
                msg=str(response.json().get("error",{}).get("message",""))[:220]
            raise AIError(f"AI API returned {response.status_code}. {msg}")
        return response.json()
    except (requests.exceptions.RequestException,ValueError) as exc:
        raise AIError(f"Couldn't reach the AI service: {exc}") from exc

def answer_question(question:str,api_key:str,rows:list[dict],squad_ids:set[int],
                    bank_m:float,risk:str,gw:int,horizon:int,api_call=None)->tuple[str,list[str]]:
    question=str(question).strip()[:600]
    if not question: raise AIError("Enter a question.")
    if not api_key.strip(): raise AIError("Enter a Gemini API key.")
    api_call=api_call or _call_api
    contents=[{"role":"user","parts":[{"text":question}]}]
    calls=[]
    for _ in range(4):
        data=api_call(api_key,contents)
        choices=data.get("candidates") or []
        if not choices: raise AIError("The AI returned no answer. Try again.")
        parts=(choices[0].get("content") or {}).get("parts") or []
        functions=[p["functionCall"] for p in parts if "functionCall" in p]
        if not functions:
            answer="\n".join(p.get("text","") for p in parts if p.get("text","")).strip()
            if not calls:
                return "The AI didn't check live player data. Ask for a transfer or player comparison.",[]
            return (answer or "The AI returned no explanation. Please retry."),calls
        if len(calls)>=6: raise AIError("Too many tool calls; ask a narrower question.")
        contents.append({"role":"model","parts":parts})
        results=[]
        for fn in functions[:6-len(calls)]:
            name=str(fn.get("name",""))
            args=fn.get("args") or {}
            result=execute_tool(name,args,rows,squad_ids,bank_m,risk,gw,horizon)
            calls.append(name)
            results.append({"functionResponse":{"name":name,"response":{"result":result}}})
        contents.append({"role":"user","parts":results})
    raise AIError("The AI couldn't finish. Ask a shorter question.")
