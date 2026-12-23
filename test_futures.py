
import requests
import time
from datetime import datetime, timezone

BASE = "https://api.beyinfinance.com/tradingdata"

def get_data(params):
    r = requests.get(BASE, params=params, timeout=30)
    r.raise_for_status()
    return r.json()

now = int(time.time() * 1000)

print("SUNUCU UTC:", datetime.now(timezone.utc).isoformat())

for interval in ["1h", "4h"]:
    data = get_data({
        "request_type": "get_klines",
        "symbol": "BTCUSDT",
        "interval": interval,
        "limit": 200,
        "market": "futures"
    })

    candles = data.get("klines", [])
    print("\nZAMAN DILIMI:", interval)
    print("Mum sayisi:", len(candles))

    if candles:
        for label, candle in [
            ("SONDAN 2. MUM", candles[-2]),
            ("SON MUM", candles[-1])
        ]:
            print(label)
            print("Acilis:", datetime.fromtimestamp(
                candle["open_time"] / 1000, timezone.utc))
            print("Kapanis:", datetime.fromtimestamp(
                candle["close_time"] / 1000, timezone.utc))
            print("Veri cekilme:", datetime.fromtimestamp(
                candle["fetched_at"] / 1000, timezone.utc))
            print("Kapanmis mi:", candle["close_time"] < now)

        print("Son iki mum arasindaki acilis farki (dakika):",
              (candles[-1]["open_time"] -
               candles[-2]["open_time"]) / 60000)

print("\nZAMAN KONTROLU TAMAMLANDI")
