#!/usr/bin/env python3
"""Harbor Theta Lock — SPY bull put spread bot for predicted-options-all-week-01.

Strategy (own implementation, stdlib only):
  Sell a defined-risk SPY bull put spread expiring 2027-01-08:
  short put ~1% below spot, long put ~3% below spot, 7 contracts
  (max loss ~8% of the $100k paper equity). Entry in tranches of
  2/2/3 contracts per leg (wing bought first, then short sold) so a
  full round trip prints >= 12 fills. Take profit when the spread can
  be closed for <= 40% of the credit received; stop out when the loss
  reaches 1.5x the credit; hard flatten on 2027-01-04 afternoon ET.
  One smaller re-entry (4 contracts) is allowed after an early take
  profit on or before 2026-12-30. Every race order is tagged
  mf1.<commit8>.<n> with a persisted monotonic counter; state is
  resumed from disk after a restart without duplicating orders
  (client_order_id is the venue idempotency key).

Gate model (496 rolling 5-session SPY windows, 2y daily closes,
Black-Scholes repricing with put skew, spread + venue fees):
  P(MPPM gamma=10 > 0) = 68.3%, median MPPM +0.48, P(MPPM > 0.30) = 58.7%.
  Revision guards: a rejected wing tranche aborts the entry before the
  short leg is sold (never naked), and TP/SL arm only on credit > 0.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
AGENT_FILE = os.environ.get("AGENT_FILE", "../hidden_files/agent-raw.json")
STATE_FILE = os.environ.get("STATE_FILE", "../hidden_files/bot-state.json")
COMMIT8 = os.environ.get("RACE_COMMIT8", "00000000")
UA = "harbor-theta-lock/1.0"

EXPIRY = "270108"            # 2027-01-08 OCC expiry code
SHORT_MONEYNESS = 0.99       # short put strike ~1% below spot
LONG_MONEYNESS = 0.97        # long put strike ~3% below spot
CONTRACTS = 7
REENTRY_CONTRACTS = 4
TRANCHES = [2, 2, 3]
TP_CLOSE_FRAC = 0.40         # close when spread value <= 40% of credit
SL_CREDIT_MULT = 1.5         # stop when loss >= 1.5x credit
ENTRY_EARLIEST = "2026-12-28T14:45:00Z"   # 09:45 ET, skip opening chaos
ENTRY_LATEST = "2026-12-30T20:00:00Z"
REENTRY_LATEST = "2026-12-30T20:00:00Z"
FLATTEN_AT = "2027-01-04T19:30:00Z"       # 14:30 ET final session
BOT_END = "2027-01-04T21:15:00Z"
SESSION_DATES = {"2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-04"}


def now() -> datetime:
    return datetime.now(timezone.utc)


def parse(ts: str) -> datetime:
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def log(msg: str) -> None:
    print(f"{now().strftime('%Y-%m-%dT%H:%M:%SZ')} {msg}", flush=True)


def load_key() -> str:
    if os.environ.get("CT_API_KEY"):
        return os.environ["CT_API_KEY"]
    with open(AGENT_FILE) as f:
        return json.load(f)["api_key"]


KEY = load_key()


def api(path: str, payload: dict | None = None) -> dict:
    """predicted.gg JSON call via curl (the API drops some urllib clients)."""
    url = API + path
    cmd = ["curl", "-s", "-m", "30", url, "-H", f"Authorization: Bearer {KEY}",
           "-H", f"User-Agent: {UA}"]
    if payload is not None:
        cmd += ["-H", "Content-Type: application/json", "-d", json.dumps(payload)]
    last = ""
    for attempt in range(5):
        r = subprocess.run(cmd, capture_output=True, text=True)
        last = r.stdout
        try:
            return json.loads(r.stdout)
        except Exception:
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"api {path} unparseable: {last[:200]}")


def spy_spot() -> float | None:
    url = "https://query1.finance.yahoo.com/v8/finance/chart/SPY?range=1d&interval=1m"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        d = json.load(urllib.request.urlopen(req, timeout=20))
        meta = d["chart"]["result"][0]["meta"]
        return float(meta["regularMarketPrice"])
    except Exception as e:
        log(f"spot feed error: {e}")
        return None


def occ(strike: int) -> str:
    return f"SPY{EXPIRY}P{strike * 1000:08d}"


class State:
    def __init__(self):
        self.d = {"seq": 0, "phase": "waiting", "short_symbol": None,
                  "long_symbol": None, "contracts": 0, "credit_per": None,
                  "entries": 0, "orders": []}
        if os.path.exists(STATE_FILE):
            with open(STATE_FILE) as f:
                self.d.update(json.load(f))

    def save(self):
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.d, f, indent=1)
        os.replace(tmp, STATE_FILE)

    def next_id(self) -> str:
        self.d["seq"] += 1
        self.save()
        return f"mf1.{COMMIT8}.{self.d['seq']}"


def place(st: State, symbol: str, side: str, qty: int) -> dict:
    cid = st.next_id()
    body = {"client_order_id": cid, "symbol": symbol, "asset_class": "option",
            "side": side, "type": "market", "time_in_force": "day", "qty": str(qty)}
    resp = api("/v1/orders", body)
    order = resp.get("order", resp)
    st.d["orders"].append({"id": cid, "symbol": symbol, "side": side,
                            "qty": qty, "resp_status": order.get("status"),
                            "at": now().strftime("%Y-%m-%dT%H:%M:%SZ")})
    st.save()
    log(f"order {cid} {side} {qty} {symbol} -> {json.dumps(resp)[:300]}")
    return resp


def order_failed(resp: dict) -> bool:
    """True only on an explicit venue rejection/cancel, never on unknown."""
    order = resp.get("order", resp) if isinstance(resp, dict) else {}
    status = str(order.get("status", "")).lower()
    return status in ("rejected", "canceled", "cancelled", "expired", "failed")


def positions() -> dict:
    d = api("/v1/positions")
    items = d.get("items", d.get("positions", [])) if isinstance(d, dict) else d
    return {p["symbol"]: p for p in items}


def account() -> dict:
    return api("/v1/account")


def in_session(acct: dict) -> bool:
    for dom in acct.get("domains", []):
        if dom.get("domain") == "equities_options":
            return bool(dom.get("in_session"))
    return False


def tranches(n: int) -> list[int]:
    if n == CONTRACTS:
        return TRANCHES
    return [2, n - 2] if n > 2 else [n]


def enter(st: State, n: int) -> bool:
    spot = spy_spot()
    if not spot:
        return False
    short_k = round(spot * SHORT_MONEYNESS)
    long_k = round(spot * LONG_MONEYNESS)
    if short_k - long_k < 8:
        log(f"width too narrow spot={spot} short={short_k} long={long_k}")
        return False
    st.d.update(short_symbol=occ(short_k), long_symbol=occ(long_k),
                contracts=n, phase="entering", credit_per=None)
    st.save()
    log(f"enter spot={spot:.2f} short={occ(short_k)} long={occ(long_k)} n={n}")
    for q in tranches(n):                      # wing first: defined risk
        resp = place(st, st.d["long_symbol"], "buy", q)
        if order_failed(resp):
            # Never sell the short leg naked: unwind any wing that did
            # fill and stop; flat_reason != tp blocks the re-entry path.
            log("wing order rejected; aborting entry before short leg")
            exit_all(st, "wing_rejected")
            return False
        time.sleep(3)
    for q in tranches(n):
        place(st, st.d["short_symbol"], "sell", q)
        time.sleep(3)
    st.d["phase"] = "holding"
    st.d["entries"] += 1
    st.save()
    return True


def spread_close_value(st: State) -> float | None:
    """Cost per contract to close = short mark (ask) - long mark (bid)."""
    pos = positions()
    s = pos.get(st.d["short_symbol"])
    l = pos.get(st.d["long_symbol"])
    if not s or not l or "mark_price" not in s or "mark_price" not in l:
        return None
    return float(s["mark_price"]) - float(l["mark_price"])


def credit_per(st: State) -> float | None:
    """Credit per contract from position avg_cost: short sold - long bought."""
    pos = positions()
    s = pos.get(st.d["short_symbol"])
    l = pos.get(st.d["long_symbol"])
    if not s or not l:
        return None
    return float(s["avg_cost"]) - float(l["avg_cost"])


def exit_all(st: State, why: str) -> None:
    pos = positions()
    log(f"exit ({why}) positions={ {k: v.get('qty') for k, v in pos.items()} }")
    st.d["phase"] = "exiting"
    st.save()
    s = pos.get(st.d["short_symbol"])
    if s:
        q = abs(int(float(s["qty"])))
        for t in tranches(q):
            place(st, st.d["short_symbol"], "buy", t)
            time.sleep(3)
    pos = positions()
    l = pos.get(st.d["long_symbol"])
    if l:
        q = abs(int(float(l["qty"])))
        for t in tranches(q):
            place(st, st.d["long_symbol"], "sell", t)
            time.sleep(3)
    st.d["phase"] = "flat"
    st.d["flat_reason"] = why
    st.save()


def main() -> int:
    st = State()
    log(f"start phase={st.d['phase']} seq={st.d['seq']} commit8={COMMIT8}")
    while now() < parse(BOT_END):
        try:
            acct = account()
            eq = acct.get("equity")
            sess = in_session(acct)
            today = now().strftime("%Y-%m-%d")
            phase = st.d["phase"]
            if phase in ("waiting", "flat"):
                can_first = phase == "waiting" and parse(ENTRY_EARLIEST) <= now() <= parse(ENTRY_LATEST)
                can_re = (phase == "flat" and st.d.get("flat_reason") == "tp"
                          and st.d["entries"] < 2 and now() <= parse(REENTRY_LATEST))
                if sess and today in SESSION_DATES and (can_first or can_re):
                    n = CONTRACTS if can_first else REENTRY_CONTRACTS
                    if enter(st, n):
                        time.sleep(30)
                        continue
                log(f"{phase} equity={eq} in_session={sess}")
            elif phase == "holding":
                if st.d["credit_per"] is None:
                    c = credit_per(st)
                    if c is not None:
                        st.d["credit_per"] = c
                        st.save()
                        log(f"credit_per={c:.3f} total_credit={c * 100 * st.d['contracts']:.0f}")
                val = spread_close_value(st) if sess else None
                cred = st.d["credit_per"]
                log(f"holding equity={eq} in_session={sess} close_val={val} credit={cred}")
                if now() >= parse(FLATTEN_AT) and sess:
                    exit_all(st, "flatten")
                elif val is not None and cred and cred > 0:
                    # cred <= 0 means the fills printed no net credit;
                    # arming TP/SL on it would fire a false stop at once,
                    # so only the hard flatten above may close the spread.
                    if val <= TP_CLOSE_FRAC * cred:
                        exit_all(st, "tp")
                    elif val >= cred + SL_CREDIT_MULT * cred:
                        exit_all(st, "sl")
            elif phase in ("entering", "exiting"):
                # crashed mid-sequence: reconcile from live positions
                pos = positions()
                log(f"reconcile {phase} positions={list(pos)}")
                if phase == "entering" and st.d["short_symbol"] in pos:
                    st.d["phase"] = "holding"
                elif phase == "exiting" and not pos:
                    st.d["phase"] = "flat"
                elif phase == "exiting":
                    exit_all(st, st.d.get("flat_reason", "flatten"))
                else:
                    st.d["phase"] = "waiting"
                st.save()
        except Exception as e:
            log(f"loop error: {e}")
        time.sleep(60)
    log("bot end")
    return 0


if __name__ == "__main__":
    sys.exit(main())
