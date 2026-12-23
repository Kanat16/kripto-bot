
import requests

BASE = "https://api.beyinfinance.com/tradingdata"

def test_api(name, params):
    print("\nTEST:", name)

    try:
        response = requests.get(BASE, params=params, timeout=25)
        print("HTTP:", response.status_code)
        response.raise_for_status()

        data = response.json()
        print("YANIT:", str(data)[:1200])

        return data

    except Exception as e:
        print("HATA:", str(e))
        return None


# 1. Binance Futures coin listesi ve hacim
ticker = test_api("FUTURES COIN LISTESI", {
    "request_type": "market_ticker",
    "market": "futures",
    "page": 0,
    "limit": 5
})

# 2. BTCUSDT Futures 1 saatlik mumlar
hourly = test_api("BTC FUTURES 1H MUM", {
    "request_type": "get_klines",
    "symbol": "BTCUSDT",
    "interval": "1h",
    "limit": 3,
    "market": "futures"
})

# 3. BTCUSDT Futures 4 saatlik mumlar
four_hour = test_api("BTC FUTURES 4H MUM", {
    "request_type": "get_klines",
    "symbol": "BTCUSDT",
    "interval": "4h",
    "limit": 3,
    "market": "futures"
})

print("\n========== SONUC ==========")

if ticker:
    items = ticker.get("items", [])
    print("Coin sayisi:", len(items))
    print("Piyasa:", items[0].get("market_type") if items else "Liste bos")
    print("Cache bilgisi:", ticker.get("_cache", "Belirtilmemis"))

if hourly:
    print("1H mum sayisi:", len(hourly.get("klines", [])))
    print("1H piyasa:", hourly.get("market"))

if four_hour:
    print("4H mum sayisi:", len(four_hour.get("klines", [])))
    print("4H piyasa:", four_hour.get("market"))
