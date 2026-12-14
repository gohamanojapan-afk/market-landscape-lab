"""Private, loopback-only Nikkei 225 quote bridge. No credentials or quotes are published.
Use an authorized Yahoo Finance or Twelve Data connection; requests are on demand.
Run: python private_quote.py --provider yahoo (requires yfinance).
"""
import argparse
import getpass
import json
import math
import os
import re
import threading
import time
import urllib.request
import urllib.error
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ARCHIVE = "https://raw.githubusercontent.com/gohamanojapan-afk/market-landscape-lab/terrain-archive/phase2/"
QUOTE = "https://api.twelvedata.com/quote?symbol=N225&country=Japan&interval=1min"
ASSET = re.compile(r"(?:manifest|live-forecast|slope-stats|alarm-stats|preopen)\.json|forecast-history/\d{8}\.json|\d{6}/\d{8}\.(?:json|bin)")
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None
OPENER = urllib.request.build_opener(NoRedirect)

def normalize(data, now=None):
    now = time.time() if now is None else now
    if data.get("status") == "error":
        raise ValueError("provider denied request; check N225 intraday entitlement")
    if data.get("symbol") != "N225" or data.get("currency") != "JPY":
        raise ValueError("unexpected instrument or currency")
    if not re.search(r"nikkei", str(data.get("name", "")), re.I):
        raise ValueError("instrument name does not identify Nikkei")
    price = float(data["close"])
    # The API timestamp refers to the candle open, not request time.
    stamp = data.get("last_quote_at")
    if not isinstance(stamp, (int, float)) or isinstance(stamp, bool):
        raise ValueError("provider did not supply last_quote_at")
    if not math.isfinite(price) or not 20000 <= price <= 100000 or not math.isfinite(stamp) or stamp <= 0 or stamp > now + 60:
        raise ValueError("invalid price or timestamp")
    return dict(symbol="N225", price=price, timestamp=datetime.fromtimestamp(stamp, timezone.utc).isoformat(), source="Twelve Data N225 (personal; 1min quote)")

class QuoteClient:
    def __init__(self, key):
        self.key = key
        self.lock = threading.Lock()
        self.cached = None
        self.at = 0
    def fetch(self):
        with self.lock:
            if self.cached is not None and time.monotonic() - self.at < 270:
                return self.cached
            req = urllib.request.Request(QUOTE, headers={"Authorization": "apikey " + self.key, "Accept": "application/json"})
            with OPENER.open(req, timeout=12) as response:
                data = json.loads(response.read(65536))
            result = normalize(data)
            self.cached, self.at = result, time.monotonic()
            return result

class YahooQuoteClient:
    def fetch(self):
        import yfinance as yf
        from latest_quote import latest, JST
        ticker = yf.Ticker("^N225")
        frame = ticker.history(period="1d", interval="1m", auto_adjust=False, raise_errors=True, timeout=8)
        meta = ticker.history_metadata
        if meta.get("symbol") != "^N225" or meta.get("currency") != "JPY" or meta.get("instrumentType") != "INDEX":
            raise ValueError("Unexpected cash instrument or currency")
        return latest([(t.to_pydatetime(), v) for t, v in frame["Close"].items()], datetime.now(JST))

def normalize_futures(rows, now):
    from datetime import timedelta
    valid = []
    for stamp, value in rows:
        if stamp.tzinfo is None:
            continue
        try: price = float(value)
        except (ValueError, TypeError): continue
        if not math.isfinite(price) or not 20000 <= price <= 100000 or not timedelta(0) <= now-stamp <= timedelta(hours=18):
            continue
        valid.append((stamp, price))
    if not valid: raise ValueError("No recent valid NIY futures price")
    stamp, price = max(valid, key=lambda x:x[0])
    return dict(symbol="NIY=F",price=round(price,2),timestamp=stamp.isoformat(),source="Yahoo Finance NIY=F / 1min bar (possibly delayed)")

class YahooFuturesClient:
    def fetch(self):
        import yfinance as yf
        ticker = yf.Ticker("NIY=F")
        frame = ticker.history(period="5d",interval="1m",auto_adjust=False,raise_errors=True,timeout=8)
        meta = ticker.history_metadata
        if meta.get("currency") != "JPY" or meta.get("instrumentType") != "FUTURE" or meta.get("symbol") != "NIY=F":
            raise ValueError("Unexpected instrument or currency")
        return normalize_futures([(t.to_pydatetime(),v) for t,v in frame["Close"].items()],datetime.now(timezone.utc))


class PrivatePERClient:
    """Only an explicitly licensed feed, or a licensed provider's local JSON export.
    Never scrape public pages or publish data. Keep the archive outside the repository.
    """
    def __init__(self, source, cache, token=None):
        from urllib.parse import urlsplit
        self.source, self.cache, self.token = source, Path(cache).expanduser().resolve(), token
        self.lock = threading.Lock()
        self.at = 0
        self.last = None
        if self.cache == ROOT or ROOT in self.cache.parents:
            raise ValueError("PER cache must be outside the repository")
        self.remote = source.startswith("https://")
        if self.remote:
            u = urlsplit(source)
            if not u.hostname or u.username or u.password or u.query or u.fragment:
                raise ValueError("Use HTTPS URL without credentials, query or fragment")
        elif "://" in source:
            raise ValueError("Only HTTPS or a local licensed JSON file is supported")
        else:
            self.source = Path(source).expanduser().resolve()
            if self.source == ROOT or ROOT in self.source.parents or self.source == self.cache:
                raise ValueError("Source must be outside repo and distinct from cache")

    @staticmethod
    def clean(data):
        from datetime import date
        from zoneinfo import ZoneInfo
        today = datetime.now(ZoneInfo("Asia/Tokyo")).date()
        rows = data.get("rows") if isinstance(data, dict) else None
        if not isinstance(rows, list) or not 0 < len(rows) <= 20000:
            raise ValueError("Invalid PER rows")
        out = {}
        for row in rows:
            d = str(row["date"]).replace("-", "").replace("/", "")
            if not re.fullmatch(r"[0-9]{8}", d) or date(int(d[:4]), int(d[4:6]), int(d[6:])) > today:
                raise ValueError("Invalid PER date")
            vals = [row[k] for k in ("close", "weighted", "index")]
            if not all(type(v) in (int,float) and math.isfinite(v) and 0 < v <= lim for v,lim in zip(vals,(1000000,1000,1000))):
                raise ValueError("Invalid PER numeric value")
            out[d] = dict(date=d, close=vals[0], weighted=vals[1], index=vals[2])
        return out

    def fetch(self):
        import tempfile
        with self.lock:
            if self.last is not None and time.monotonic()-self.at < 900:
                return self.last
            if self.remote:
                headers = {"Accept":"application/json"}
                if self.token: headers["Authorization"] = "Bearer " + self.token
                with OPENER.open(urllib.request.Request(self.source, headers=headers), timeout=15) as response:
                    raw = response.read(8_000_001)
            else:
                with self.source.open("rb") as response:
                    raw = response.read(8_000_001)
            if len(raw)>8_000_000: raise ValueError("PER response too large")
            rows = self.clean(json.loads(raw))
            if self.cache.exists():
                with self.cache.open("rb") as f: old=f.read(8_000_001)
                if len(old)>8_000_000: raise ValueError("PER cache too large")
                rows = {**self.clean(json.loads(old)), **rows}
            data = {"rows":[rows[d] for d in sorted(rows)[-20000:]]}
            self.cache.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.cache.parent, prefix=".per-")
            try:
                with os.fdopen(fd,"w",encoding="utf-8") as f: json.dump(data,f,allow_nan=False)
                os.replace(tmp,self.cache)
            finally:
                if os.path.exists(tmp): os.unlink(tmp)
            self.last, self.at = data, time.monotonic()
            return data

def per_selftest():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        src, cache = Path(d)/"source.json",Path(d)/"archive.json"
        def row(day, p): return dict(date=day,close=58000,weighted=p,index=18)
        src.write_text(json.dumps({"rows":[row("2024-01-04",15)]}))
        c=PrivatePERClient(str(src),cache)
        assert len(c.fetch()["rows"])==1
        src.write_text(json.dumps({"rows":[row("2024-01-05",16)]}))
        c.at=time.monotonic()-901
        assert len(c.fetch()["rows"])==2
        saved=cache.read_bytes()
        src.write_text(json.dumps({"rows":[row("2024-02-30",16)]}))
        c.at=time.monotonic()-901
        try: c.fetch()
        except ValueError: pass
        else: raise AssertionError("invalid date accepted")
        assert cache.read_bytes()==saved
        try: PrivatePERClient(str(src), ROOT/"per.json")
        except ValueError: pass
        else: raise AssertionError("repo cache accepted")
        class Fake:
            def fetch(self): return {"rows":[row("2024-01-04",15)]}
        with ThreadingHTTPServer(("127.0.0.1",0),BaseHTTPRequestHandler) as server:
            port=server.server_address[1]
            server.RequestHandlerClass=handler(None,port,per_client=Fake())
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                url=f"http://127.0.0.1:{port}/per.json"
                with urllib.request.urlopen(url) as resp:
                    assert json.load(resp)["rows"][0]["weighted"]==15
                    assert resp.headers.get("Access-Control-Allow-Origin") is None
                try: urllib.request.urlopen(urllib.request.Request(url,headers={"Origin":"https://foreign.invalid"}))
                except urllib.error.HTTPError as e: assert e.code==403
                else: raise AssertionError("foreign origin accepted")
            finally: server.shutdown()
    print("Private PER archive and loopback endpoint tests passed (synthetic data).")

def handler(client, port, futures_client=None, per_client=None):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass
        def send_bytes(self, status, data, content_type):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        def do_GET(self):
            # No LAN/public binding, no cross-origin API, no arbitrary proxy URLs.
            if self.headers.get("Host") not in {f"127.0.0.1:{port}", f"localhost:{port}"} or self.headers.get("Sec-Fetch-Site") == "cross-site":
                self.send_bytes(403, b"Forbidden", "text/plain")
                return
            path = self.path
            try:
                if path in ("/", "/daily.html"):
                    html = (ROOT / "phase2/daily.html").read_text(encoding="utf-8")
                    html = html.replace('href="index.html"', 'href="https://gohamanojapan-afk.github.io/market-landscape-lab/phase2/"')
                    html = html.replace('<html lang="ja">', '<html lang="ja" data-private-quote="true"'+(' data-private-per="true"' if per_client else '')+'>')
                    self.send_bytes(200, html.encode(), "text/html; charset=utf-8")
                elif path in ("/quote.json", "/futures.json", "/per.json"):
                    if self.headers.get("Origin") not in (None, f"http://127.0.0.1:{port}", f"http://localhost:{port}"):
                        self.send_bytes(403, b"Forbidden", "text/plain")
                        return
                    selected = client if path == "/quote.json" else per_client if path == "/per.json" else futures_client
                    if selected is None:
                        self.send_bytes(404, b"Provider unavailable", "text/plain")
                        return
                    self.send_bytes(200, json.dumps(selected.fetch(), allow_nan=False).encode(), "application/json")
                elif ASSET.fullmatch(path.lstrip("/")):
                    with OPENER.open(ARCHIVE + path.lstrip("/"), timeout=15) as response:
                        data = response.read(20_000_001)
                    if len(data) > 20_000_000:
                        raise ValueError("archive too large")
                    self.send_bytes(200, data, "application/octet-stream" if path.endswith(".bin") else "application/json")
                else:
                    self.send_bytes(404, b"Not found", "text/plain")
            except urllib.error.HTTPError as e:
                # Do not forward vendor response bodies, request headers or secrets.
                self.send_bytes(e.code if 400 <= e.code < 600 else 502, b"Upstream unavailable", "text/plain")
            except Exception:
                self.send_bytes(502, b"Upstream unavailable or invalid data", "text/plain")
    return Handler

def selftest():
    a = dict(symbol="N225", name="Nikkei 225", currency="JPY", close="60407.23", last_quote_at=1700000000)
    q = normalize(a, 1700000060)
    assert q["price"] == 60407.23 and q["timestamp"] == "2023-11-14T22:13:20+00:00"
    for bad in [dict(a, symbol="NI225"), dict(a, currency="USD"), dict(a, last_quote_at=None), dict(a, last_quote_at=1700000300), dict(a, close="NaN"), dict(a, name="Nikkei futures", symbol="NKD"), dict(a, status="error")]:
        try: normalize(bad, 1700000060)
        except (ValueError, KeyError, TypeError): pass
        else: raise AssertionError("accepted bad quote")
    assert ASSET.fullmatch("202612/20261207.bin") and not ASSET.fullmatch("../secret")
    assert ASSET.fullmatch("forecast-history/20261207.json") and not ASSET.fullmatch("https://other.host/data")
    from datetime import timedelta
    now = datetime(2026,12,8,0,0,tzinfo=timezone.utc)
    fq = normalize_futures([(now-timedelta(hours=19),59000),(now-timedelta(minutes=3),60000),(now-timedelta(minutes=1),60010),(now+timedelta(minutes=1),99999)],now)
    assert fq["symbol"]=="NIY=F" and fq["price"]==60010
    class FakeFutures:
        def fetch(self): return fq
    class FakeClient:
        def fetch(self): return q
    with ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler) as server:
        port = server.server_address[1]
        server.RequestHandlerClass = handler(FakeClient(), port, FakeFutures())
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            url = f"http://127.0.0.1:{port}/quote.json"
            with urllib.request.urlopen(url) as response:
                assert json.load(response) == q
                assert response.headers["Cache-Control"] == "no-store"
                assert response.headers.get("Access-Control-Allow-Origin") is None
            with urllib.request.urlopen(url.replace("quote.json","futures.json")) as response:
                assert json.load(response)==fq
                assert response.headers.get("Access-Control-Allow-Origin") is None
            for headers in [{"Origin": "https://elsewhere.invalid"}, {"Host": "elsewhere.invalid"}, {"Sec-Fetch-Site": "cross-site"}]:
                try: urllib.request.urlopen(urllib.request.Request(url, headers=headers))
                except urllib.error.HTTPError as e: assert e.code == 403
                else: raise AssertionError("accepted foreign origin")
        finally: server.shutdown()
    print("Private quote bridge tests passed (synthetic fixture; not an actual vendor quote).")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--self-test", action="store_true")
    p.add_argument("--live-test", action="store_true", help="With provider permission, retrieve both real Yahoo prices once; do not publish")
    p.add_argument("--port", type=int, default=8766)
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--per-source", help="Licensed HTTPS JSON endpoint or local licensed JSON export")
    p.add_argument("--per-cache", default=str(Path.home()/".market-landscape-lab"/"per.json"))
    p.add_argument("--provider", choices=["yahoo", "twelvedata"], default="yahoo")
    args = p.parse_args()
    if args.self_test:
        selftest()
        per_selftest()
        return
    print("Personal use only. Confirm permission for automated retrieval and local display from your selected provider, including NIY=F futures if using Yahoo. No redistribution.")
    if input("確認済みの場合のみ YES と入力: ").strip() != "YES":
        return
    if args.live_test:
        if args.provider != "yahoo":
            raise SystemExit("--live-test requires the Yahoo provider")
        failed = False
        for label, client in [("cash", YahooQuoteClient()), ("futures", YahooFuturesClient())]:
            try:
                print(label, json.dumps(client.fetch(), ensure_ascii=False, allow_nan=False))
            except Exception as e:
                print(label, "FAILED:", type(e).__name__, str(e)[:200])
                failed = True
        raise SystemExit(1 if failed else 0)
    if args.provider == "yahoo":
        client = YahooQuoteClient()
    else:
        key = os.environ.get("TWELVEDATA_API_KEY") or getpass.getpass("Twelve Data API key (not saved): ")
        if not key.strip():
            raise SystemExit("API key required")
        client = QuoteClient(key.strip())
    per_client = None
    if args.per_source:
        print("PER: confirm written permission for acquisition, automated processing, storage and display; do not use unlicensed public-site data.")
        if input("PER利用許諾確認済みの場合のみ YES: ").strip() != "YES":
            raise SystemExit("PER authorization required")
        per_client = PrivatePERClient(args.per_source, args.per_cache, os.environ.get("MLL_PER_BEARER_TOKEN"))
    # Fetch only in response to private browser requests.
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler(client, args.port, YahooFuturesClient() if args.provider == "yahoo" else None, per_client)) as server:
        url = f"http://127.0.0.1:{args.port}/daily.html"
        print("Private dashboard:", url)
        if not args.no_browser: webbrowser.open(url)
        try: server.serve_forever()
        except KeyboardInterrupt: pass
if __name__ == "__main__":
    main()
