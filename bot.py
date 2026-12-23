#!/usr/bin/env python3
# TARAMA16 - Binance USD-M Futures sinyal tarayici
# Veri: Beyin Finance public market-data gateway
# Emir gondermez; yalnizca Telegram bildirimi yapar.

import os
import re
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import requests
from bs4 import BeautifulSoup

API_BASE = "https://api.beyinfinance.com/tradingdata"
TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

TOP_SYMBOLS = int(os.getenv("TOP_SYMBOLS", "100"))
MIN_SCORE = int(os.getenv("MIN_SCORE", "5"))
VOLUME_MULTIPLIER = float(os.getenv("VOLUME_MULTIPLIER", "1.50"))
MAX_ALERTS_PER_SIDE = int(os.getenv("MAX_ALERTS_PER_SIDE", "5"))

CRYPTO_BASES = set("""
BTC ETH BNB SOL XRP DOGE ADA LINK AVAX DOT LTC BCH UNI AAVE INJ FIL ALGO TRX XLM FET
ZEC NEAR HYPE SKYAI HOME INIT PEPE STRK WLD RIVER SUI O TAO ONDO PUMP POWER TRUMP
WLFI XMR ARB VVV NBIS LIT KOMA GRIFFAIN FIGHT MIRA ASTER USELESS FRAX ANT DIA
1000PEPE RUNE ETC EOS ATOM APT OP SEI TIA JUP JTO PYTH WIF BONK FLOKI SHIB
SAND MANA AXS GALA IMX LDO MKR COMP CRV SNX DYDX GMX ENS MASK ZRX BAT CHZ ENJ
ICP THETA HBAR VET EGLD FLOW KAVA ROSE MINA ONE IOTA ZIL QTUM WAVES XTZ DASH
ZEN RVN KAS TON NOT BOME TURBO MEW PEOPLE ARKM BLUR MAGIC PENDLE EIGEN
ENA ETHFI RENDER RSR SUSHI YFI 1INCH COTI CELO ANKR API3 BAND BAL BNT
""".split())

EXCLUDED_BASES = set("""
USDT USDC BUSD FDUSD TUSD USDP DAI USDE USDS XUSD RLUSD PAXG
""".split())

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (compatible; TARAMA16/3.1)",
    "Accept": "application/json, text/plain, */*",
})


def request_json(url, params=None, headers=None, timeout=25, attempts=3):
    last_error = None
    for attempt in range(attempts):
        try:
            response = session.get(url, params=params, headers=headers, timeout=timeout)
            if response.status_code == 429 or response.status_code >= 500:
                wait = min(2 ** attempt, 12)
                print(f"HTTP {response.status_code}; {wait} sn sonra tekrar denenecek.")
                time.sleep(wait)
                continue
            response.raise_for_status()
            return response.json()
        except Exception as exc:
            last_error = exc
            if attempt < attempts - 1:
                time.sleep(min(2 ** attempt, 8))
    raise RuntimeError(f"HTTP/JSON istegi basarisiz: {last_error}")


def beyin(request_type, **params):
    return request_json(API_BASE, {"request_type": request_type, **params})


def telegram_send(message):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        raise RuntimeError(
            "TELEGRAM_BOT_TOKEN veya TELEGRAM_CHAT_ID GitHub Secrets icinde eksik."
        )
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    response = session.post(
        url,
        json={
            "chat_id": TELEGRAM_CHAT_ID,
            "text": message,
            "disable_web_page_preview": True,
        },
        timeout=20,
    )
    response.raise_for_status()
    if not response.json().get("ok"):
        raise RuntimeError("Telegram mesaj gonderimini onaylamadi.")


def _binance_cms_get(params):
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 Chrome/126.0 Safari/537.36"
        ),
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://www.binance.com/en/support/announcement",
        "clienttype": "web",
        "lang": "en",
    }
    errors = []
    endpoints = (
        "/bapi/composite/v1/public/cms/article/list/query",
        "/bapi/apex/v1/public/apex/cms/article/list/query",
    )
    for host in ("https://www.binance.com", "https://www.binance.info"):
        for endpoint in endpoints:
            try:
                result = request_json(
                    host + endpoint,
                    params=params,
                    headers=headers,
                    timeout=20,
                    attempts=2,
                )
                return result.get("data") or {}
            except Exception as exc:
                errors.append(f"{host}{endpoint}: {exc}")
    raise RuntimeError(
        "Binance duyuru API adresleri okunamadi: " + " | ".join(errors[-2:])
    )


def get_delist_symbols():
    """Binance CMS duyuru listesinden USD-M Futures delist sembollerini arar."""
    data = _binance_cms_get({
        "type": 1,
        "catalogId": 161,
        "pageNo": 1,
        "pageSize": 50,
    })
    articles = list(data.get("articles") or [])
    if not articles:
        for catalog in data.get("catalogs") or []:
            if catalog.get("catalogId") in (None, 161):
                articles.extend(catalog.get("articles") or [])

    if not articles:
        raise RuntimeError(
            "Binance Delisting kategorisi bos veya beklenen formatta degil."
        )

    blocked = set()
    checked = 0
    for article in articles:
        title = str(article.get("title") or "").strip()
        code = str(article.get("code") or article.get("id") or "").strip()
        low = title.lower()
        if not code or "futures" not in low or not (
            "delist" in low or "delisting" in low
        ):
            continue

        article_url = f"https://www.binance.com/en/support/announcement/{code}"
        try:
            response = session.get(article_url, timeout=20)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "html.parser")
            article_text = soup.get_text(" ", strip=True)
            if "USDⓈ-M" not in article_text and "USDⓈ-M" not in response.text:
                continue
            checked += 1
            blocked.update(
                re.findall(r"\b[A-Z0-9]{2,20}(?:USDT|USDC)\b", article_text.upper())
            )
            time.sleep(0.15)
        except Exception as exc:
            raise RuntimeError(
                f"Binance delist makalesi okunamadi ({code}): {exc}"
            )

    print(
        f"Binance resmi duyurulari: {len(articles)} kayit, "
        f"{checked} USD-M Futures delist makalesi, {len(blocked)} sembol."
    )
    return blocked


def get_symbols():
    data = beyin("market_ticker", market="futures", page=0, limit=1000)
    items = data.get("items", [])
    candidates = []

    for item in items:
        symbol = str(item.get("symbol", "")).upper()
        if not symbol.endswith("USDT"):
            continue
        base = symbol[:-4]
        if base in EXCLUDED_BASES or base not in CRYPTO_BASES:
            continue
        if item.get("market_type") not in (None, "futures"):
            continue
        try:
            volume = float(item.get("quote_volume_24h") or 0)
        except (TypeError, ValueError):
            volume = 0
        if volume > 0:
            candidates.append((symbol, volume))

    candidates.sort(key=lambda item: item[1], reverse=True)
    return candidates[:TOP_SYMBOLS]


def candles(symbol, interval, limit=150, min_candles=60):
    """
    Mumlari alir ve acik mumlari eler.
    min_candles parametresi sayesinde gunluk Pivot icin 1 mum yeterlidir.
    """
    data = beyin(
        "get_klines",
        symbol=symbol,
        interval=interval,
        limit=limit,
        market="futures",
    )
    rows = data.get("klines", [])
    if not rows:
        raise ValueError(f"{interval} mum verisi bos")

    df = pd.DataFrame(rows)
    required = [
        "open_time", "close_time", "open", "high", "low", "close", "volume"
    ]
    missing = [column for column in required if column not in df.columns]
    if missing:
        raise ValueError(
            f"{interval} mum verisinde eksik alanlar: {', '.join(missing)}"
        )

    for column in required:
        df[column] = pd.to_numeric(df[column], errors="coerce")

    df = (
        df.dropna(subset=required)
        .sort_values("open_time")
        .reset_index(drop=True)
    )

    # API zaman damgasi saniye olarak donerse milisaniyeye cevir.
    if not df.empty and df["close_time"].max() < 10_000_000_000:
        df["close_time"] = df["close_time"] * 1000
    if not df.empty and df["open_time"].max() < 10_000_000_000:
        df["open_time"] = df["open_time"] * 1000

    now_ms = int(time.time() * 1000)
    df = df[df["close_time"] < now_ms].copy().reset_index(drop=True)

    if len(df) < min_candles:
        raise ValueError(
            f"{interval}: yeterli kapanmis mum yok ({len(df)}/{min_candles})"
        )
    return df


def rsi(series, period=14):
    delta = series.diff()
    gain = delta.clip(lower=0).ewm(
        alpha=1 / period, adjust=False
    ).mean()
    loss = (-delta.clip(upper=0)).ewm(
        alpha=1 / period, adjust=False
    ).mean()
    rs = gain / loss.replace(0, np.nan)
    result = 100 - (100 / (1 + rs))
    result = result.mask((loss == 0) & (gain > 0), 100)
    result = result.mask((gain == 0) & (loss > 0), 0)
    return result


def add_indicators(df):
    df = df.copy()
    df["ema20"] = df["close"].ewm(span=20, adjust=False).mean()
    df["ema50"] = df["close"].ewm(span=50, adjust=False).mean()
    df["rsi"] = rsi(df["close"])

    fast = df["close"].ewm(span=12, adjust=False).mean()
    slow = df["close"].ewm(span=26, adjust=False).mean()
    df["macd"] = fast - slow
    df["macd_signal"] = df["macd"].ewm(span=9, adjust=False).mean()

    low_rsi = df["rsi"].rolling(14).min()
    high_rsi = df["rsi"].rolling(14).max()
    denom = (high_rsi - low_rsi).replace(0, np.nan)
    df["stoch_rsi"] = 100 * (df["rsi"] - low_rsi) / denom
    df["vol_avg"] = df["volume"].rolling(20).mean()
    return df.dropna().reset_index(drop=True)


def get_funding(symbol):
    """Funding yalnizca mesajda gosterilir; puanlamaya katilmaz."""
    try:
        quote = beyin("market_quote", symbol=symbol, market="futures")
        value = quote.get("funding_rate")
        return float(value) if value is not None else None
    except Exception as exc:
        print(f"{symbol}: Funding bilgisi alinamadi: {exc}")
        return None


def evaluate(symbol, volume24h, delisted):
    if symbol in delisted:
        return None

    h1 = add_indicators(candles(symbol, "1h", min_candles=60))
    h4 = add_indicators(candles(symbol, "4h", min_candles=60))
    a, prev = h1.iloc[-1], h1.iloc[-2]
    trend = h4.iloc[-1]

    long_score = 0
    short_score = 0
    long_reasons = []
    short_reasons = []

    long_trend = (
        trend["ema20"] > trend["ema50"]
        and trend["close"] > trend["ema20"]
    )
    short_trend = (
        trend["ema20"] < trend["ema50"]
        and trend["close"] < trend["ema20"]
    )

    if long_trend:
        long_score += 2
        long_reasons.append("4H ana trend yukari")
    if short_trend:
        short_score += 2
        short_reasons.append("4H ana trend asagi")

    if a["close"] > a["ema20"] > a["ema50"]:
        long_score += 1
        long_reasons.append("1H fiyat EMA20/EMA50 ustunde")
    if a["close"] < a["ema20"] < a["ema50"]:
        short_score += 1
        short_reasons.append("1H fiyat EMA20/EMA50 altinda")

    if 45 <= a["rsi"] <= 65 and a["rsi"] > prev["rsi"]:
        long_score += 1
        long_reasons.append("RSI yukari yonlu (45-65)")
    if 35 <= a["rsi"] <= 55 and a["rsi"] < prev["rsi"]:
        short_score += 1
        short_reasons.append("RSI asagi yonlu (35-55)")

    if a["macd"] > a["macd_signal"] and a["macd"] > prev["macd"]:
        long_score += 1
        long_reasons.append("MACD pozitif momentum")
    if a["macd"] < a["macd_signal"] and a["macd"] < prev["macd"]:
        short_score += 1
        short_reasons.append("MACD negatif momentum")

    if a["stoch_rsi"] > prev["stoch_rsi"] and a["stoch_rsi"] < 80:
        long_score += 1
        long_reasons.append("Stoch RSI yukari donuyor")
    if a["stoch_rsi"] < prev["stoch_rsi"] and a["stoch_rsi"] > 20:
        short_score += 1
        short_reasons.append("Stoch RSI asagi donuyor")

    if a["vol_avg"] > 0 and a["volume"] >= a["vol_avg"] * VOLUME_MULTIPLIER:
        if a["close"] > a["open"]:
            long_score += 1
            long_reasons.append(
                f"Hacim ortalamanin {VOLUME_MULTIPLIER:.2f} kati ve yesil mum"
            )
        elif a["close"] < a["open"]:
            short_score += 1
            short_reasons.append(
                f"Hacim ortalamanin {VOLUME_MULTIPLIER:.2f} kati ve kirmizi mum"
            )

    # Gunluk Pivot icin tek kapanmis gunluk mum yeterlidir.
    daily = candles(symbol, "1d", limit=10, min_candles=1)
    previous_day = daily.iloc[-1]
    pivot = (
        previous_day["high"] + previous_day["low"] + previous_day["close"]
    ) / 3

    if a["close"] > pivot:
        long_score += 1
        long_reasons.append("Fiyat gunluk Pivot ustunde")
    elif a["close"] < pivot:
        short_score += 1
        short_reasons.append("Fiyat gunluk Pivot altinda")

    direction = None
    score = 0
    reasons = []

    if long_score >= MIN_SCORE and long_score > short_score:
        direction, score, reasons = "LONG", long_score, long_reasons
    elif short_score >= MIN_SCORE and short_score > long_score:
        direction, score, reasons = "SHORT", short_score, short_reasons

    if not direction:
        return None

    funding = get_funding(symbol)
    funding_text = "Alinamadi"
    if funding is not None:
        funding_text = f"{funding * 100:.4f}%"
        if funding > 0:
            funding_text += " (pozitif: long taraf odeme yapar)"
        elif funding < 0:
            funding_text += " (negatif: short taraf odeme yapar)"
        else:
            funding_text += " (notr)"

    candle_time = datetime.fromtimestamp(
        int(a["close_time"]) / 1000,
        tz=timezone.utc,
    ).strftime("%Y-%m-%d %H:%M UTC")

    return {
        "symbol": symbol,
        "direction": direction,
        "score": score,
        "price": float(a["close"]),
        "rsi": float(a["rsi"]),
        "volume24h": volume24h,
        "reasons": reasons,
        "candle_time": candle_time,
        "funding": funding_text,
    }


def format_alert(item):
    title = (
        "🟢 GÜÇLÜ LONG ADAYI"
        if item["direction"] == "LONG"
        else "🔴 GÜÇLÜ SHORT ADAYI"
    )
    reasons = "\n".join(f"• {reason}" for reason in item["reasons"])
    return (
        f"{title}\n\n"
        f"Coin: {item['symbol']}\n"
        f"Skor: {item['score']}\n"
        f"Fiyat: {item['price']:.8g}\n"
        f"RSI: {item['rsi']:.2f}\n"
        f"Funding Rate: {item['funding']}\n"
        f"24s Hacim: {item['volume24h']:,.0f} USDT\n\n"
        f"Nedenler:\n{reasons}\n\n"
        f"1H kapanan mum: {item['candle_time']}\n"
        "Not: Bu bir islem emri degildir. Grafikte manuel teyit gerektirir."
    )


def main():
    print("TARAMA16 - TEMIZ FUTURES TARAMASI BASLIYOR")
    print("Veri kaynagi: Beyin Finance public market-data gateway")
    print("Piyasa: Binance USD-M Futures | Sinyal: 1H | Ana trend: 4H")
    print("Mum: yalnizca kapanmis | CoinGecko: kullanilmiyor")

    delisted = get_delist_symbols()
    print(f"Delist duyurularinda bulunan sozlesme: {len(delisted)}")

    symbols = get_symbols()
    print(f"Kripto allowlist + Futures ticker ile secilen coin: {len(symbols)}")
    if not symbols:
        raise RuntimeError("Filtre sonrasi taranacak sembol kalmadi.")

    found = []
    errors = []

    for index, (symbol, volume) in enumerate(symbols, start=1):
        if symbol in delisted:
            print(f"{index}/{len(symbols)} {symbol} -> DELIST, ATLANDI")
            continue

        try:
            result = evaluate(symbol, volume, delisted)
            if result:
                found.append(result)
                print(
                    f"{index}/{len(symbols)} {symbol} -> "
                    f"{result['direction']} SKOR {result['score']}"
                )
            else:
                print(f"{index}/{len(symbols)} {symbol} -> sinyal yok")
        except Exception as exc:
            errors.append((symbol, str(exc)))
            print(
                f"{index}/{len(symbols)} {symbol} -> "
                f"veri hatasi, atlandi: {exc}"
            )
        time.sleep(0.15)

    longs = sorted(
        (item for item in found if item["direction"] == "LONG"),
        key=lambda item: item["score"],
        reverse=True,
    )[:MAX_ALERTS_PER_SIDE]
    shorts = sorted(
        (item for item in found if item["direction"] == "SHORT"),
        key=lambda item: item["score"],
        reverse=True,
    )[:MAX_ALERTS_PER_SIDE]

    print(
        f"LONG: {len(longs)} | SHORT: {len(shorts)} | "
        f"Sembol hatasi: {len(errors)}"
    )

    for item in longs + shorts:
        telegram_send(format_alert(item))
        time.sleep(0.5)

    if not longs and not shorts:
        if errors and len(errors) == len(symbols):
            telegram_send(
                "TARAMA16: Tarama tamamlanamadi.\n"
                "Tum sembollerde veri hatasi olustu. GitHub Actions logunu kontrol et."
            )
        else:
            telegram_send(
                "TARAMA16 taramayi tamamladi.\n"
                "Bu turda minimum puani gecen LONG/SHORT adayi bulunamadi."
            )

    print("TARAMA16 TARAMA TAMAMLANDI")


if __name__ == "__main__":
    main()
