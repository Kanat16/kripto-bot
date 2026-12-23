
import requests

urls = [
    "https://fapi.binance.com/fapi/v1/exchangeInfo",
    "https://fapi1.binance.com/fapi/v1/exchangeInfo",
    "https://fapi2.binance.com/fapi/v1/exchangeInfo",
    "https://fapi3.binance.com/fapi/v1/exchangeInfo",
    "https://fapi4.binance.com/fapi/v1/exchangeInfo",
]

for url in urls:
    try:
        response = requests.get(url, timeout=15)
        print(url, "HTTP:", response.status_code)

        if response.status_code == 200:
            data = response.json()
            print("BAŞARILI! Futures coin sayısı:", len(data.get("symbols", [])))
        else:
            print(response.text[:200])

    except Exception as error:
        print(url, "HATA:", error)
