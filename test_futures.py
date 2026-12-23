
import requests
import time

BASE = "https://api.beyinfinance.com/tradingdata"

session = requests.Session()
session.headers.update({"User-Agent": "TARAMA16-Filter-Test/1.0"})

def get_data(params):
    response = session.get(BASE, params=params, timeout=30)
    response.raise_for_status()
    return response.json()

print("TARAMA16 - 100 SEMBOL KRIPTO FILTRE TESTI")

# Futures listesini al
data = get_data({
    "request_type": "market_ticker",
    "market": "futures",
    "page": 0,
    "limit": 1000
})

items = data.get("items", [])

# Hacmi yüksek ilk 100 USDT Futures sembolü
items = [
    x for x in items
    if x.get("symbol", "").endswith("USDT")
    and x.get("market_type") == "futures"
]

items.sort(
    key=lambda x: float(x.get("quote_volume_24h") or 0),
    reverse=True
)

items = items[:100]

crypto = []
non_crypto_or_unknown = []
errors = []

for i, item in enumerate(items, start=1):
    symbol = item["symbol"]

    try:
        info = get_data({
            "request_type": "market_symbol_info",
            "symbol": symbol
        })

        spot = info.get("spot")
        futures = info.get("futures")

        if spot is True and futures is True:
            crypto.append(symbol)
            print(f"{i}/100 {symbol} -> SPOT + FUTURES")
        else:
            non_crypto_or_unknown.append(symbol)
            print(
                f"{i}/100 {symbol} -> "
                f"SPOT={spot}, FUTURES={futures}"
            )

    except Exception as error:
        errors.append((symbol, str(error)))
        print(f"{i}/100 {symbol} -> HATA: {error}")

    time.sleep(0.15)

print("\n========== FILTRE SONUCU ==========")
print("Toplam incelenen:", len(items))
print("Spot + Futures:", len(crypto))
print("Diğer veya belirsiz:", len(non_crypto_or_unknown))
print("Hata:", len(errors))

print("\nKRIPTO ADAYLARI:")
print(", ".join(crypto))

print("\nDIGER / BELIRSIZ:")
print(", ".join(non_crypto_or_unknown))

for symbol, error in errors:
    print("HATA DETAYI:", symbol, error)

print("\nTEST TAMAMLANDI")
