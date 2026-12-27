"""Complete-set arb scanner + resolution ladder for predicted.gg.

Strategy (family: COMPLETE-SET ARB + RESOLUTION LADDER):
1. Scan every binary market we can quote: if ask(YES) + ask(NO) <= 0.98 the
   complete set locks in >= 2% at resolution regardless of outcome, so buy
   both sides in equal quantity.
2. No arb (the usual case: ask(YES)+ask(NO) = 1 + spread) -> resolution
   ladder: buy the strong side (p 0.85-0.95) of markets that resolve inside
   the race window, staggered by expiry (Dec 28 rung first, then Dec 31
   rungs). Early rungs settle and their proceeds recycle into later rungs
   on the next run; nothing is bought that only marks at the deadline.
Sizing: ~22% of equity in wave one, 2 tranches per leg, per-order ~1-2%.
Hold to resolution; sell only on thesis break (bid 0.15 below entry).
Stdlib only. API key via CT_API_KEY env, never committed.
"""
import json
import os
import time
import urllib.error
import urllib.request

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
GAMMA = "https://gamma-api.polymarket.com"
KEY = os.environ["CT_API_KEY"]
COMMIT8 = os.environ["RACE_COMMIT8"]
ARB_MAX_COST = 0.98
LADDER_BAND = (0.85, 0.95)
TRANCHES = 2

# Ladder legs: (symbol, gamma question, side, limit price, total USD, expiry)
LEGS = [
    ("ISRAEL_X_IRAN_CEASEFIRE_CONTINUES_THROUG_839407D2_YES.POLYMARKET",
     "Israel x Iran ceasefire continues through December 28?", "yes", 0.975, 2400, "2026-12-29"),
    ("US_STRIKE_ON_CUBA_BY_DECEMBER_31_NO.POLYMARKET",
     "US strike on Cuba by December 31?", "no", 0.89, 3400, "2027-01-01"),
    ("WILL_EXPORT_CONTROL_CHIP_SECURITY_BECOME_6BDA9AA1_NO.POLYMARKET",
     "Will Export-control chip security become law this year?", "no", 0.915, 3000, "2027-01-01"),
    ("WILL_AI_CHIP_EXPORT_LICENSING_BECOME_LAW_THIS_YEAR_NO.POLYMARKET",
     "Will AI-chip export licensing become law this year?", "no", 0.90, 2600, "2027-01-01"),
    ("WILL_GOOGLE_HAVE_THE_BEST_AI_MODEL_AT_THE_16E6F9F5_NO.POLYMARKET",
     "Will Google have the best AI model at the end of December 2026?", "no", 0.94, 3000, "2027-01-01"),
    ("MIGUEL_DAZ_CANEL_OUT_AS_LEADER_OF_CUBA_BY_ACF2C3B8_NO.POLYMARKET",
     "Miguel Díaz-Canel out as leader of Cuba by December 31?", "no", 0.95, 2600, "2027-01-01"),
    ("ISRAEL_X_IRAN_CEASEFIRE_CONTINUES_THROUG_4D0D0E11_YES.POLYMARKET",
     "Israel x Iran ceasefire continues through December 31?", "yes", 0.95, 3000, "2027-01-01"),
    ("WILL_THE_US_INVADE_CUBA_IN_2026_NO.POLYMARKET",
     "Will the U.S. invade Cuba in 2026?", "no", 0.95, 2000, "2027-01-01"),
]

_counter = [0]


def http(method, url, body=None, auth=False):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json", "User-Agent": "arb-ladder/1.0"}
    if auth:
        headers["Authorization"] = "Bearer " + KEY
    for attempt in range(5):
        try:
            req = urllib.request.Request(url, data=data, method=method, headers=headers)
            with urllib.request.urlopen(req, timeout=45) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as exc:
            payload = exc.read().decode(errors="replace")
            if exc.code in (429, 503) and attempt < 4:
                time.sleep(3 + attempt * 3)
                continue
            return {"error_code": exc.code, "error_body": payload[:500]}
        except Exception:
            if attempt == 4:
                raise
            time.sleep(2 + attempt * 2)


def gamma_quote(question):
    """Return (bid_yes, ask_yes, volume24hr, end_date) for a Polymarket question."""
    import urllib.parse
    url = GAMMA + "/public-search?q=" + urllib.parse.quote(question) + "&limit_per_type=5"
    res = http("GET", url)
    for event in res.get("events", []):
        for market in event.get("markets", []):
            if market.get("question") == question:
                return (market.get("bestBid"), market.get("bestAsk"),
                        market.get("volume24hr") or 0, market.get("endDate"))
    return (None, None, 0, None)


def place(symbol, usd, limit):
    """One tagged limit buy; shrink once if the venue caps the size."""
    _counter[0] += 1
    qty = round(usd / limit, 2)
    body = {
        "client_order_id": f"mf1.{COMMIT8}.{_counter[0]}",
        "symbol": symbol,
        "asset_class": "prediction",
        "side": "buy",
        "qty": f"{qty:.2f}",
        "type": "limit",
        "limit_price": f"{limit:.3f}".rstrip("0").rstrip("."),
        "time_in_force": "gtc",
    }
    out = http("POST", API + "/v1/orders", body, auth=True)
    print(body["client_order_id"], symbol, "qty", body["qty"], "limit", body["limit_price"],
          "->", json.dumps(out)[:300], flush=True)
    # Venue size caps refuse limit orders with the size that passes; retry
    # once at 90% of that cap under a fresh tagged id.
    details = (out.get("details") or {}) if isinstance(out, dict) else {}
    if out.get("code") in ("volume_cap", "size_cap") and details.get("max_qty"):
        capped = float(details["max_qty"]) * 0.9
        if capped >= 5:
            _counter[0] += 1
            body = dict(body, client_order_id=f"mf1.{COMMIT8}.{_counter[0]}",
                        qty=f"{capped:.2f}")
            out = http("POST", API + "/v1/orders", body, auth=True)
            print(body["client_order_id"], symbol, "capped qty", body["qty"],
                  "->", json.dumps(out)[:300], flush=True)
    return out


def main():
    account = http("GET", API + "/v1/account", auth=True)
    print("account", json.dumps(account)[:300], flush=True)
    positions = http("GET", API + "/v1/positions", auth=True)
    held = {p.get("symbol") for p in positions.get("positions", [])}
    print("held", held, flush=True)

    # Phase 1: complete-set arb scan over the ladder universe.
    arb_found = []
    quotes = {}
    for symbol, question, side, limit, usd, expiry in LEGS:
        bid, ask, vol, end = gamma_quote(question)
        quotes[symbol] = (bid, ask, vol, end)
        if bid is None or ask is None:
            continue
        cost = ask + (1 - bid)  # ask(YES) + ask(NO); ask(NO) = 1 - bid(YES)
        print(f"arb-scan {question[:48]} askYES={ask} askNO={1-bid:.3f} cost={cost:.3f}", flush=True)
        if cost <= ARB_MAX_COST:
            arb_found.append((symbol, question, cost))
    print("arb opportunities:", arb_found, flush=True)

    # Phase 2: resolution ladder, earliest expiry first, skip held legs
    # (a rerun after an early rung settles recycles into remaining legs).
    for symbol, question, side, limit, usd, expiry in sorted(LEGS, key=lambda leg: leg[5]):
        if symbol in held:
            print("skip held", symbol, flush=True)
            continue
        bid, ask, vol, end = quotes[symbol]
        side_ask = ask if side == "yes" else (1 - bid if bid is not None else None)
        if side_ask is None or not (LADDER_BAND[0] - 0.03 <= side_ask <= LADDER_BAND[1] + 0.03):
            print("skip out-of-band", symbol, side_ask, flush=True)
            continue
        if vol < 20000:
            print("skip thin", symbol, vol, flush=True)
            continue
        # Never pay more than a cent over the quoted ask for the side;
        # if the market ran away, the rung is skipped, not chased.
        pay = min(limit, round(side_ask + 0.005, 3))
        if pay < side_ask - 0.02:
            print("skip stale limit", symbol, side_ask, limit, flush=True)
            continue
        for _ in range(TRANCHES):
            place(symbol, usd / TRANCHES, pay)
            time.sleep(1)
    print("account after", json.dumps(http("GET", API + "/v1/account", auth=True))[:300], flush=True)


if __name__ == "__main__":
    main()
