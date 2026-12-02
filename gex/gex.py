"""
GEX proof-of-concept på gratisdata från Cboe (ca 15 min fördröjd).

Hämtar hela optionskedjan för SPX, SPY, QQQ och IWM från Cboe:s publika
JSON (samma data som visas på cboe.com), räknar gamma exposure per strike
och skriver resultatet till docs/gex.json som docs/gex.html visar.

Bara Pythons standardbibliotek, precis som agent.py.

Formel per kontrakt (dollar som dealers behöver hedga per 1 % rörelse):
    GEX = gamma * OI * 100 * S^2 * 0.01
Calls räknas positivt och puts negativt ("naiv" modell: dealers antas
vara long calls och short puts). Se docs/gex.html för förklaring.

Kör lokalt:   python gex/gex.py
Testdata:     python gex/gex.py --input-dir /sökväg/med/SPY.json ...
"""

import argparse
import datetime as dt
import gzip
import json
import math
import os
import re
import sys
import time
import urllib.request

try:
    from zoneinfo import ZoneInfo
    ET = ZoneInfo("America/New_York")
except Exception:  # pragma: no cover - reserv om tzdata saknas
    ET = dt.timezone(dt.timedelta(hours=-5))

TICKERS = [  # (visningsnamn, Cboe-symbol)
    ("SPX", "_SPX"),
    ("SPY", "SPY"),
    ("QQQ", "QQQ"),
    ("IWM", "IWM"),
]
URL = "https://cdn.cboe.com/api/global/delayed_quotes/options/{}.json"
OUT = os.path.join(os.path.dirname(__file__), "..", "docs", "gex.json")

RISK_FREE = 0.04          # ungefärlig kort ränta, påverkar gamma marginellt
STRIKE_WINDOW = 0.06      # spara strikes inom ±6 % av spot
PROFILE_RANGE = 0.06      # gamma-profil för flip: ±6 % av spot
PROFILE_STEPS = 121
MIN_T = 15 / (60 * 24 * 365)  # minst 15 minuter kvar, undviker division med 0

SYMBOL_RE = re.compile(r"^(?P<root>[A-Z]+)(?P<exp>\d{6})(?P<cp>[CP])(?P<strike>\d{8})$")


# ---------------------------------------------------------------- hämtning

def fetch(cboe_symbol, input_dir=None):
    """Returnerar Cboe-JSON som dict (från nätet eller från fil vid test)."""
    if input_dir:
        with open(os.path.join(input_dir, f"{cboe_symbol}.json"), encoding="utf-8") as f:
            return json.load(f)
    req = urllib.request.Request(
        URL.format(cboe_symbol),
        headers={
            # Cboe:s CDN svarar inte alltid på anrop utan vanlig webbläsar-UA
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
        },
    )
    last_err = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return json.loads(raw)
        except Exception as e:  # nätverksfel: försök igen
            last_err = e
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"Kunde inte hämta {cboe_symbol}: {last_err}")


# ---------------------------------------------------------------- matte

def bs_gamma(S, K, T, iv, r=RISK_FREE):
    """Black-Scholes-gamma (samma för call och put)."""
    if S <= 0 or K <= 0 or T <= 0 or iv <= 0:
        return 0.0
    sqrtT = math.sqrt(T)
    d1 = (math.log(S / K) + (r + 0.5 * iv * iv) * T) / (iv * sqrtT)
    return math.exp(-0.5 * d1 * d1) / (math.sqrt(2 * math.pi) * S * iv * sqrtT)


def years_to_expiry(exp_date, now_et):
    """Tid kvar till kl 16:00 ET på förfallodagen, i år."""
    expiry = dt.datetime.combine(exp_date, dt.time(16, 0), tzinfo=ET)
    return max((expiry - now_et).total_seconds() / (365 * 24 * 3600), MIN_T)


def dollar_gamma(gamma, contracts, S):
    """Dollar att hedga per 1 % rörelse."""
    return gamma * contracts * 100 * S * S * 0.01


# ---------------------------------------------------------------- analys

def parse_contracts(data, now_et):
    """Gör om Cboe:s lista till enkla dictar. Hoppar över utgångna kontrakt."""
    today = now_et.date()
    out = []
    for o in data.get("options", []):
        m = SYMBOL_RE.match(o.get("option", ""))
        if not m:
            continue
        exp = dt.datetime.strptime(m["exp"], "%y%m%d").date()
        if exp < today:
            continue
        out.append({
            "exp": exp,
            "cp": m["cp"],
            "K": int(m["strike"]) / 1000.0,
            "oi": float(o.get("open_interest") or 0),
            "vol": float(o.get("volume") or 0),
            "iv": float(o.get("iv") or 0),
            "gamma": float(o.get("gamma") or 0),
            "T": years_to_expiry(exp, now_et),
        })
    return out


def find_flip(contracts, S):
    """
    Räknar total GEX vid tänkta spotpriser (S ± 6 %) och letar upp där den
    byter tecken. Returnerar (flip-nivå eller None, profil-lista).
    """
    usable = [c for c in contracts if c["oi"] > 0 and c["iv"] > 0]
    levels = [S * (1 - PROFILE_RANGE + 2 * PROFILE_RANGE * i / (PROFILE_STEPS - 1))
              for i in range(PROFILE_STEPS)]
    profile = []
    for L in levels:
        total = 0.0
        for c in usable:
            g = bs_gamma(L, c["K"], c["T"], c["iv"])
            sign = 1 if c["cp"] == "C" else -1
            total += sign * dollar_gamma(g, c["oi"], L)
        profile.append(total)

    # nollgenomgångar, välj den närmast nuvarande pris
    crossings = []
    for i in range(1, len(levels)):
        a, b = profile[i - 1], profile[i]
        if a == 0 or (a < 0) != (b < 0):
            x = levels[i - 1] + (levels[i] - levels[i - 1]) * (a / (a - b) if a != b else 0)
            crossings.append(x)
    flip = min(crossings, key=lambda x: abs(x - S)) if crossings else None
    return flip, [[round(L, 2), round(v)] for L, v in zip(levels, profile)]


def analyse(name, raw, now_et):
    data = raw.get("data", raw)
    S = float(data.get("current_price") or data.get("close") or 0)
    if S <= 0:
        raise RuntimeError(f"{name}: saknar spotpris")
    contracts = parse_contracts(data, now_et)
    today = now_et.date()
    expiries = sorted({c["exp"] for c in contracts})
    zero_dte = expiries[0] if expiries else None  # närmaste förfall ("0DTE" om det är idag)

    strikes = {}
    net_total = 0.0
    for c in contracts:
        g = c["gamma"] if c["gamma"] > 0 else bs_gamma(S, c["K"], c["T"], c["iv"])
        sign = 1 if c["cp"] == "C" else -1
        oi_gex = sign * dollar_gamma(g, c["oi"], S)
        vol_gex = sign * dollar_gamma(g, c["vol"], S)
        net_total += oi_gex
        row = strikes.setdefault(c["K"], {"all": 0.0, "calls": 0.0, "puts": 0.0,
                                          "near": 0.0, "vol": 0.0, "oi": 0.0})
        row["all"] += oi_gex
        row["vol"] += vol_gex
        row["oi"] += c["oi"]
        if c["cp"] == "C":
            row["calls"] += oi_gex
        else:
            row["puts"] += oi_gex
        if c["exp"] == zero_dte:
            row["near"] += oi_gex

    in_window = {K: v for K, v in strikes.items() if abs(K / S - 1) <= STRIKE_WINDOW}
    if not in_window:
        raise RuntimeError(f"{name}: inga strikes nära spot")

    call_wall = max(in_window, key=lambda K: in_window[K]["calls"])
    put_wall = min(in_window, key=lambda K: in_window[K]["puts"])
    king = max(in_window, key=lambda K: abs(in_window[K]["all"]))
    flip, profile = find_flip(contracts, S)

    return {
        "name": name,
        "spot": round(S, 2),
        "prev_close": data.get("prev_day_close") or data.get("close"),
        "net_gex": round(net_total),
        "regime": "positiv" if net_total >= 0 else "negativ",
        "flip": round(flip, 2) if flip else None,
        "call_wall": call_wall,
        "put_wall": put_wall,
        "king": king,
        "nearest_expiry": zero_dte.isoformat() if zero_dte else None,
        "nearest_is_today": zero_dte == today,
        "contracts": len(contracts),
        "expiries": len(expiries),
        "strikes": [
            {"k": K, **{k: round(v) for k, v in in_window[K].items()}}
            for K in sorted(in_window, reverse=True)
        ],
        "profile": profile,
    }


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", help="läs <symbol>.json härifrån i stället för Cboe (test)")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--now", help="låtsas-tid i ET, t.ex. 2026-12-02T11:15 (test)")
    args = ap.parse_args()

    now_et = (dt.datetime.fromisoformat(args.now).replace(tzinfo=ET)
              if args.now else dt.datetime.now(ET))

    result = {"generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
              "generated_et": now_et.isoformat(timespec="minutes"),
              "source": "Cboe delayed quotes (ca 15 min fördröjning)",
              "tickers": [], "errors": []}
    for name, sym in TICKERS:
        t0 = time.time()
        try:
            raw = fetch(sym, args.input_dir)
            res = analyse(name, raw, now_et)
            res["data_timestamp"] = raw.get("timestamp")
            result["tickers"].append(res)
            print(f"{name}: spot {res['spot']}  netto {res['net_gex']/1e9:+.2f} mdr/1%  "
                  f"flip {res['flip']}  CW {res['call_wall']}  PW {res['put_wall']}  "
                  f"({res['contracts']} kontrakt, {time.time()-t0:.1f}s)")
        except Exception as e:
            print(f"{name}: FEL {e}", file=sys.stderr)
            result["errors"].append(f"{name}: {e}")

    if not result["tickers"]:
        print("Ingen data alls, skriver inte över gex.json", file=sys.stderr)
        sys.exit(1)

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Skrev {args.out}")


if __name__ == "__main__":
    main()
