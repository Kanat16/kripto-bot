
import requests
import time
import json

BASE = "https://api.beyinfinance.com/tradingdata"

session = requests.Session()
session.headers.update({"User-Agent": "TARAMA16-Metadata-Test/1.0"})

def get_data(params):
    response = session.get(BASE, params=params, timeout=30)
    response.raise_for_status()
    return response.json()

print("TARAMA16 - FUTURES VARLIK TURU TESTI")

# Futures listesini al
data = get_data({
    "request_type": "market_ticker",
    "market": "futures",
    "page": 0,
    "limit": 1000
})

items = data.get("items", [])

print("\nTOPLAM SEMBOL:", len(items))
print("\nLISTEDEKI ALANLAR:")

if items:
    print(json.dumps(items[0], indent=2, ensure_ascii=False))

# Kripto ve kripto dışı olabileceğini düşündüğümüz örnekler
test_symbols = [
    "BTCUSDT",
    "ETHUSDT",
    "XRPUSDT",
    "SOLUSDT",
    "NVDAUSDT",
    "AAPLUSDT",
    "XAUUSDT",
    "SPYUSDT"
]

print("\n========== SEMBOL BILGI TESTI ==========")

for symbol in test_symbols:
    print("\nSEMBOL:", symbol)

    try:
        info = get_data({
            "request_type": "market_symbol_info",
            "symbol": symbol
        })

        print(json.dumps(info, indent=2, ensure_ascii=False))

    except Exception as error:
        print("HATA:", error)

    time.sleep(0.2)

print("\nMETADATA TESTI TAMAMLANDI")
