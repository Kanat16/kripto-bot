
import requests
import time
from datetime import datetime, timezone

BASE = "https://api.beyinfinance.com/tradingdata"
LIMIT = 100
TIMEFRAMES = ["1h", "4h"]

session = requests.Session()
session.headers.update({"User-Agent": "TARAMA16-Futures-Test/1.0"})


def get_data(params):
    response = session.get(BASE, params=params, timeout=25)
    response.raise_for_status()
    return response.json()


print("TARAMA16 - FUTURES 100 COIN BAGLANTI TESTI")
print("UTC:", datetime.now(timezone.utc).isoformat())

# 1) Futures coin listesini al
print("\n1. FUTURES COIN LISTESI")

ticker_data = get_data({
    "request_type": "market_ticker",
    "market": "futures",
    "page": 0,
    "limit": 1000
})

if ticker_data.get("_cache", {}).get("stale") is True:
    raise RuntimeError("UYARI: Coin listesi eski cache verisi!")

items = ticker_data.get("items", [])

symbols = [
    item["symbol"]
    for item in items
    if item.get("symbol", "").endswith("USDT")
    and item.get("market_type") == "futures"
]

# Hacmi yüksek ilk 100 USDT Futures coinini seç
volume_map = {
    item["symbol"]: float(item.get("quote_volume_24h") or 0)
    for item in items
    if item.get("symbol") in symbols
}

symbols.sort(key=lambda s: volume_map.get(s, 0), reverse=True)
symbols = symbols[:LIMIT]

print("Futures USDT coin sayisi:", len(symbols))

if not symbols:
    raise RuntimeError("Futures coin listesi bos geldi!")

# 2) Her coin için 1H ve 4H mumlarını kontrol et
results = {tf: {"ok": 0, "error": 0, "closed": 0} for tf in TIMEFRAMES}
errors = []

for index, symbol in enumerate(symbols, start=1):
    print(f"\n[{index}/{len(symbols)}] {symbol}")

    for interval in TIMEFRAMES:
        try:
            data = get_data({
                "request_type": "get_klines",
                "symbol": symbol,
                "interval": interval,
                "limit": 3,
                "market": "futures"
            })

            if data.get("market") != "futures":
                raise ValueError("Veri Futures olarak işaretlenmemiş!")

            candles = data.get("klines", [])
            if len(candles) < 2:
                raise ValueError("Yeterli mum verisi yok!")

            now_ms = int(time.time() * 1000)
            closed = [
                candle for candle in candles
                if int(candle["close_time"]) < now_ms
            ]

            if not closed:
                raise ValueError("Kapanmış mum bulunamadı!")

            latest = closed[-1]

            results[interval]["ok"] += 1
            results[interval]["closed"] += 1

            print(
                interval,
                "OK | Son kapanan mum:",
                datetime.fromtimestamp(
                    int(latest["close_time"]) / 1000,
                    timezone.utc
                ).isoformat()
            )

        except Exception as error:
            results[interval]["error"] += 1
            errors.append((symbol, interval, str(error)))
            print(interval, "HATA:", error)

        time.sleep(0.10)

# 3) Sonuç
print("\n========== TEST SONUCU ==========")
print("Toplam coin:", len(symbols))

for interval in TIMEFRAMES:
    result = results[interval]
    print(
        interval,
        "| Basarili:", result["ok"],
        "| Hata:", result["error"],
        "| Kapali mum:", result["closed"]
    )

print("\nHata sayisi:", len(errors))

for symbol, interval, error in errors[:20]:
    print("HATA DETAYI:", symbol, interval, error)

passed = (
    len(symbols) == LIMIT
    and all(results[tf]["ok"] >= 90 for tf in TIMEFRAMES)
)

print("\nGENEL SONUC:", "BASARILI" if passed else "KONTROL GEREKIYOR")
print("TEST TAMAMLANDI")
