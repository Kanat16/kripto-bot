
import requests
import time

BASE = "https://api.beyinfinance.com/tradingdata"

def get_data(name, params):
    print("\nTEST:", name)
    try:
        r = requests.get(BASE, params=params, timeout=30)
        print("HTTP:", r.status_code)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        print("HATA:", e)
        return None

# 1. Futures coin listesinin tamamı
ticker = get_data("FUTURES COIN LISTESI", {
    "request_type": "market_ticker",
    "market": "futures",
    "page": 0,
    "limit": 1000
})

# 2. BTC Futures fiyat ve funding
quote = get_data("BTC FUTURES FUNDING", {
    "request_type": "market_quote",
    "symbol": "BTCUSDT",
    "market": "futures"
})

# 3. 200 adet 1H mum
hourly = get_data("BTC 1H 200 MUM", {
    "request_type": "get_klines",
    "symbol": "BTCUSDT",
    "interval": "1h",
    "limit": 200,
    "market": "futures"
})

# 4. 200 adet 4H mum
four_hour = get_data("BTC 4H 200 MUM", {
    "request_type": "get_klines",
    "symbol": "BTCUSDT",
    "interval": "4h",
    "limit": 200,
    "market": "futures"
})

print("\n========== SONUC ==========")

if ticker:
    items = ticker.get("items", [])
    print("Coin sayisi:", len(items))
    print("Toplam:", ticker.get("total"))
    print("Tum liste Futures mi:",
          all(x.get("market_type") == "futures" for x in items))

if quote:
    print("BTC fiyat:", quote.get("last_price"))
    print("Funding:", quote.get("funding_rate"))

now = int(time.time() * 1000)

for name, result in [("1H", hourly), ("4H", four_hour)]:
    if result:
        candles = result.get("klines", [])
        print(name, "mum sayisi:", len(candles))
        if candles:
            last = candles[-1]
            print(name, "son mum kapanis zamani:", last.get("close_time"))
            print(name, "son mum kapandi mi:",
                  last.get("close_time", now) < now)
