import os
import time
import requests
import pandas as pd
import numpy as np
from datetime import datetime, timezone

# TARAMA16 - Binance USD-M Futures sinyal tarayici
# Veri: Beyin Finance public market-data gateway
# Emir gondermez. Yalnizca Telegram bildirimi yapar.

API_BASE = "https://api.beyinfinance.com/tradingdata"
TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

TOP_SYMBOLS = int(os.getenv("TOP_SYMBOLS", "100"))
MIN_SCORE = int(os.getenv("MIN_SCORE", "5"))
VOLUME_MULTIPLIER = float(os.getenv("VOLUME_MULTIPLIER", "1.50"))
MAX_ALERTS_PER_SIDE = int(os.getenv("MAX_ALERTS_PER_SIDE", "5"))

# Yalnizca taninmis kripto varliklar. Liste disindakiler guvenli tarafta kalmak
# icin taranmaz. Yeni coin eklemek icin once kripto oldugu teyit edilmelidir.
CRYPTO_BASES = set("""
BTC ETH BNB SOL XRP DOGE ADA LINK AVAX DOT LTC BCH UNI AAVE INJ FIL ALGO TRX XLM FET
ZEC NEAR HYPE SKYAI HOME INIT PEPE STRK WLD RIVER SUI O TAO ONDO PUMP POWER TRUMP
WLFI XMR ARB VVV NBIS LIT KOMA GRIFFAIN FIGHT MIRA ASTER USELESS FRAX ANT DIA
1000PEPE RUNE ETC EOS ATOM APT OP SEI TIA JUP JTO PYTH WIF BONK FLOKI SHIB
SAND MANA AXS GALA IMX LDO MKR COMP CRV SNX DYDX GMX ENS MASK ZRX BAT CHZ ENJ
ICP THETA HBAR VET EGLD FLOW KAVA ROSE MINA ONE IOTA ZIL QTUM WAVES XTZ DASH
XMR ZEN RVN KAS TON NOT BOME TURBO MEW PEOPLE ARKM BLUR MAGIC PENDLE EIGEN
ENA ETHFI RENDER RSR SUSHI YFI 1INCH COTI CELO ANKR API3 BAND BAL BNT
""".split())

# Stablecoin ve itibari/emtia temsilleri taranmaz.
EXCLUDED_BASES = set("""
USDT USDC BUSD FDUSD TUSD USDP DAI USDE USDS XUSD RLUSD FRAX PAXG
""".split())

session = requests.Session()
session.headers.update({"User-Agent": "TARAMA16/2.0"})


def get_json(url, params=None, timeout=25, attempts=3):
    last_error = None
    for attempt in range(attempts):
        try:
            r = session.get(url, params=params, timeout=timeout)
            if r.status_code == 429 or r.status_code >= 500:
                wait = min(2 ** attempt, 12)
                time.sleep(wait)
                continue
            r.raise_for_status()
            return r.json()
        except Exception as exc:
            last_error = exc
            time.sleep(min(2 ** attempt, 12))
    raise RuntimeError(f"API istegi basarisiz: {last_error}")


def beyin(request_type, **params):
    query = {"request_type": request_type, **params}
    return get_json(API_BASE, query)


def telegram_send(message):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        raise RuntimeError("TELEGRAM_BOT_TOKEN veya TELEGRAM_CHAT_ID eksik.")
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    response = session.post(
        url,
        json={"chat_id": TELEGRAM_CHAT_ID, "text": message, "disable_web_page_preview": True},
        timeout=20
    )
    response.raise_for_status()
    result = response.json()
    if not result.get("ok"):
        raise RuntimeError(f"Telegram hata: {result}")


def get_delist_symbols():
    """
    Binance'in resmi Delisting duyuru sayfasini okur ve yalnizca USD-M
    Futures delist duyurularindaki sembolleri toplar.
    Duyuru sayfasi veya ilgili makale okunamazsa bot sinyal gondermez.
    """
    from bs4 import BeautifulSoup
    import re
    from urllib.parse import urljoin

    listing_url = "https://www.binance.com/en/support/announcement/list/0000000161"
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; TARAMA16/2.1)",
        "Accept-Language": "en-US,en;q=0.9",
    }

    response = session.get(listing_url, headers=headers, timeout=25)
    response.raise_for_status()
    html = response.text
    soup = BeautifulSoup(html, "html.parser")
    page_text = soup.get_text(" ", strip=True)

    if "Delisting" not in page_text or "Binance" not in page_text:
        raise RuntimeError("Binance resmi delist duyuru sayfasi dogrulanamadi.")

    article_links = []
    for a in soup.find_all("a", href=True):
        title = a.get_text(" ", strip=True)
        href = a["href"]
        title_lower = title.lower()
        is_futures_delist = (
            "futures" in title_lower
            and ("delist" in title_lower or "delisting" in title_lower)
        )
        if is_futures_delist and ("/support/announcement/detail/" in href):
            full_url = urljoin("https://www.binance.com", href)
            if full_url not in article_links:
                article_links.append(full_url)

    # Binance liste sayfasinda son duyurular listelenir. Yalnizca Futures
    # delist baslikli makaleler acilir; Spot/Margin/Alpha duyurulari alinmaz.
    blocked = set()
    checked_articles = 0
    symbol_pattern = re.compile(r"\b[A-Z0-9]{2,20}(?:USDT|USDC)\b")

    for article_url in article_links[:15]:
        article_response = session.get(
            article_url, headers=headers, timeout=25
        )
        article_response.raise_for_status()
        article_soup = BeautifulSoup(article_response.text, "html.parser")
        article_text = article_soup.get_text(" ", strip=True)

        # Makalenin gerçekten USD-M Futures sözleşmelerini anlattığını doğrula.
        if "USDⓈ-M" not in article_text and "USDⓈ-M" not in article_response.text:
            continue

        symbols = symbol_pattern.findall(article_text.upper())
        blocked.update(symbols)
        checked_articles += 1
        time.sleep(0.2)

    # Sayfa okunmuş ve geçerli olsa bile listede henüz Futures delist duyurusu
    # olmayabilir; bu durumda boş liste geçerlidir. Sayfa/HTTP hatası fail-closed.
    print(
        f"Binance resmi duyurulari: {len(article_links)} Futures delist "
        f"makalesi bulundu, {checked_articles} makale incelendi, "
        f"{len(blocked)} sozlesme sembolu ayiklandi."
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
        if volume <= 0:
            continue
        candidates.append((symbol, volume, item.get("last_price")))
    candidates.sort(key=lambda x: x[1], reverse=True)
    return candidates[:TOP_SYMBOLS]


def candles(symbol, interval, limit=150):
    data = beyin(
        "get_klines", symbol=symbol, interval=interval,
        limit=limit, market="futures"
    )
    rows = data.get("klines", [])
    if not rows:
        raise ValueError("Mum verisi bos")
    df = pd.DataFrame(rows)
    required = ["open_time", "close_time", "open", "high", "low", "close", "volume"]
    if any(col not in df.columns for col in required):
        raise ValueError("Mum verisi beklenen alanlari icermiyor")
    for col in ["open", "high", "low", "close", "volume"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["close_time"] = pd.to_numeric(df["close_time"], errors="coerce")
    df = df.dropna(subset=required).sort_values("open_time").reset_index(drop=True)

    # Yalnizca kapanmis mumlar: close_time, simdiki UTC zamanindan kucuk olmali.
    now_ms = int(time.time() * 1000)
    df = df[df["close_time"] < now_ms].copy().reset_index(drop=True)
    if len(df) < 60:
        raise ValueError("Yeterli sayida kapanmis mum yok")
    return df


def rsi(series, period=14):
    delta = series.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/period, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/period, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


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


def evaluate(symbol, volume24h, delisted):
    if symbol in delisted:
        return None
    h1 = add_indicators(candles(symbol, "1h"))
    h4 = add_indicators(candles(symbol, "4h"))
    a, prev = h1.iloc[-1], h1.iloc[-2]
    trend = h4.iloc[-1]

    long_score = 0
    short_score = 0
    long_reasons, short_reasons = [], []

    # 4H ana trend filtresi
    long_trend = trend["ema20"] > trend["ema50"] and trend["close"] > trend["ema20"]
    short_trend = trend["ema20"] < trend["ema50"] and trend["close"] < trend["ema20"]
    if long_trend:
        long_score += 2
        long_reasons.append("4H ana trend yukari")
    if short_trend:
        short_score += 2
        short_reasons.append("4H ana trend asagi")

    # 1H EMA yonu ve fiyat konumu
    if a["close"] > a["ema20"] > a["ema50"]:
        long_score += 1
        long_reasons.append("1H fiyat EMA20/EMA50 ustunde")
    if a["close"] < a["ema20"] < a["ema50"]:
        short_score += 1
        short_reasons.append("1H fiyat EMA20/EMA50 altinda")

    # RSI bolgesi ve yonu
    if 45 <= a["rsi"] <= 65 and a["rsi"] > prev["rsi"]:
        long_score += 1
        long_reasons.append("RSI yukari yonlu (45-65)")
    if 35 <= a["rsi"] <= 55 and a["rsi"] < prev["rsi"]:
        short_score += 1
        short_reasons.append("RSI asagi yonlu (35-55)")

    # MACD momentumu
    if a["macd"] > a["macd_signal"] and a["macd"] > prev["macd"]:
        long_score += 1
        long_reasons.append("MACD pozitif momentum")
    if a["macd"] < a["macd_signal"] and a["macd"] < prev["macd"]:
        short_score += 1
        short_reasons.append("MACD negatif momentum")

    # Stoch RSI donus zamanlamasi
    if a["stoch_rsi"] > prev["stoch_rsi"] and a["stoch_rsi"] < 80:
        long_score += 1
        long_reasons.append("Stoch RSI yukari donuyor")
    if a["stoch_rsi"] < prev["stoch_rsi"] and a["stoch_rsi"] > 20:
        short_score += 1
        short_reasons.append("Stoch RSI asagi donuyor")

    # Hacim teyidi
    if a["vol_avg"] > 0 and a["volume"] >= a["vol_avg"] * VOLUME_MULTIPLIER:
        if a["close"] > a["open"]:
            long_score += 1
            long_reasons.append("Hacim ortalamanin 1.5 kati ve yesil mum")
        elif a["close"] < a["open"]:
            short_score += 1
            short_reasons.append("Hacim ortalamanin 1.5 kati ve kirmizi mum")

    # Gunluk pivot (onceki gunluk mumdan klasik pivot)
    d1 = candles(symbol, "1d", limit=10)
    if len(d1) >= 2:
        prev_day = d1.iloc[-1]
        pivot = (prev_day["high"] + prev_day["low"] + prev_day["close"]) / 3
        if a["close"] > pivot:
            long_score += 1
            long_reasons.append("Fiyat gunluk Pivot ustunde")
        elif a["close"] < pivot:
            short_score += 1
            short_reasons.append("Fiyat gunluk Pivot altinda")

    # Funding bu veri kaynaginda dogrulanmis response semasi olmadan skora katilmaz.
    direction = None
    score = 0
    reasons = []
    if long_score >= MIN_SCORE and long_score > short_score:
        direction, score, reasons = "LONG", long_score, long_reasons
    elif short_score >= MIN_SCORE and short_score > long_score:
        direction, score, reasons = "SHORT", short_score, short_reasons

    if not direction:
        return None

    candle_time = datetime.fromtimestamp(
        int(a["close_time"]) / 1000, tz=timezone.utc
    ).strftime("%Y-%m-%d %H:%M UTC")
    return {
        "symbol": symbol, "direction": direction, "score": score,
        "price": float(a["close"]), "rsi": float(a["rsi"]),
        "volume24h": volume24h, "reasons": reasons,
        "candle_time": candle_time
    }


def format_alert(item):
    title = "🟢 GÜÇLÜ LONG ADAYI" if item["direction"] == "LONG" else "🔴 GÜÇLÜ SHORT ADAYI"
    reasons = "\n".join(f"• {reason}" for reason in item["reasons"])
    return (
        f"{title}\n\n"
        f"Coin: {item['symbol']}\n"
        f"Skor: {item['score']}\n"
        f"Fiyat: {item['price']:.8g}\n"
        f"RSI: {item['rsi']:.2f}\n"
        f"24s Hacim: {item['volume24h']:,.0f} USDT\n\n"
        f"Nedenler:\n{reasons}\n\n"
        f"1H kapanan mum: {item['candle_time']}\n"
        "Not: Bu bir işlem emri değildir. Grafikte manuel teyit gerektirir."
    )


def main():
    print("TARAMA16 - COINGECKO'SUZ FUTURES TARAMASI BASLIYOR")
    print("Veri kaynagi: Beyin Finance public market-data gateway")
    print("Sinyal: 1H | Ana trend: 4H | Mum: sadece kapanmis")

    # Delist verisi kontrol edilemezse tarama ve bildirim durur.
    delisted = get_delist_symbols()
    print(f"Delist takviminde bulunan sozlesme: {len(delisted)}")

    symbols = get_symbols()
    print(f"Kripto allowlist ile eslesen, hacme gore secilen sembol: {len(symbols)}")
    if not symbols:
        raise RuntimeError("Filtre sonrasi taranacak sembol kalmadi.")

    found = []
    errors = []
    for index, (symbol, volume, _) in enumerate(symbols, start=1):
        if symbol in delisted:
            print(f"{index}/{len(symbols)} {symbol} -> DELIST, ATLANDI")
            continue
        try:
            result = evaluate(symbol, volume, delisted)
            if result:
                found.append(result)
                print(f"{index}/{len(symbols)} {symbol} -> {result['direction']} SKOR {result['score']}")
            else:
                print(f"{index}/{len(symbols)} {symbol} -> sinyal yok")
        except Exception as exc:
            errors.append((symbol, str(exc)))
            print(f"{index}/{len(symbols)} {symbol} -> veri hatasi, atlandi: {exc}")
        time.sleep(0.15)

    longs = sorted(
        [x for x in found if x["direction"] == "LONG"],
        key=lambda x: x["score"], reverse=True
    )[:MAX_ALERTS_PER_SIDE]
    shorts = sorted(
        [x for x in found if x["direction"] == "SHORT"],
        key=lambda x: x["score"], reverse=True
    )[:MAX_ALERTS_PER_SIDE]

    print(f"LONG: {len(longs)} | SHORT: {len(shorts)} | Sembol hatasi: {len(errors)}")
    for item in longs + shorts:
        telegram_send(format_alert(item))
        time.sleep(0.5)

    if not longs and not shorts:
        telegram_send(
            "TARAMA16 taramayi tamamladi.\n"
            "Bu turda minimum puani gecen LONG/SHORT adayi bulunamadi."
        )

    print("TARAMA16 TARAMA TAMAMLANDI")


if __name__ == "__main__":
    main()
