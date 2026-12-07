"""One delayed Nikkei 225 quote; no analysis. Use only with data-provider permission."""
import argparse
import json
import math
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")

def latest(rows, now):
    for stamp, value in reversed(list(rows)):
        if stamp.tzinfo is None:
            continue
        stamp = stamp.astimezone(JST)
        try:
            price = float(value)
        except (TypeError, ValueError):
            continue
        if stamp.date() != now.date() or stamp > now or not math.isfinite(price) or not 20000 <= price <= 100000:
            continue
        return dict(symbol="^N225", price=round(price, 2), timestamp=stamp.isoformat(), source="Yahoo Finance ^N225 / 1分足（遅延の可能性）")
    raise ValueError("No valid same-session quote")

def market_window(now):
    return now.weekday() < 5 and (9, 0) <= (now.hour, now.minute) <= (15, 35)

def selftest():
    now = datetime(2026, 12, 7, 10, 5, tzinfo=JST)
    rows = [(now.replace(day=4), 59900), (now.replace(minute=2), 60407.234), (now.replace(minute=3), float("nan")), (now.replace(minute=6), 60450)]
    assert latest(rows, now)["price"] == 60407.23
    assert latest(rows, now)["timestamp"] == "2026-12-07T10:02:00+09:00"
    assert market_window(now) and not market_window(now.replace(hour=16))
    try:
        latest(rows[:1], now)
    except ValueError:
        pass
    else:
        raise AssertionError("Accepted previous-session data")
    print("Latest quote self-test passed (fixture only).")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--self-test", action="store_true")
    p.add_argument("--authorized", action="store_true", help="Only when automated retrieval and intended use are permitted")
    p.add_argument("--output", default="quote.json")
    args = p.parse_args()
    if args.self_test:
        selftest()
        return
    if not args.authorized:
        raise SystemExit("Provider authorization required")
    now = datetime.now(JST)
    if not market_window(now):
        print("Outside market window; no quote published.")
        return
    import yfinance as yf
    frame = yf.Ticker("^N225").history(period="1d", interval="1m", auto_adjust=False, raise_errors=True)
    q = latest([(t.to_pydatetime(), v) for t, v in frame["Close"].items()], now)
    path = Path(args.output)
    path.write_text(json.dumps(q, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print("Same-session quote validated.")

if __name__ == "__main__":
    main()
