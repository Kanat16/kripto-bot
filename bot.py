import os
import time
import logging
from datetime import datetime, timezone

import requests
import pandas as pd
import numpy as np

# ============================================================
# TARAMA16 - BINANCE USDT-M FUTURES
# 4H ana trend + 1H sinyal + MACD + Stoch RSI + Günlük Pivot
# Yalnızca tarama/bildirim yapar; otomatik işlem açmaz.
# ============================================================

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

TOP_SYMBOLS = int(os.getenv("TOP_SYMBOLS", "100"))
MIN_SCORE = int(os.getenv("MIN_SCORE", "5"))
MAX_LONG_ALERTS = int(os.getenv("MAX_LONG_ALERTS", "5"))
MAX_SHORT_ALERTS = int(os.getenv("MAX_SHORT_ALERTS", "5"))
VOLUME_MULTIPLIER = float(os.getenv("VOLUME_MULTIPLIER", "1.50"))

FUTURES_BASE = "https://fapi.binance.com"
STABLE_BASES = {
    "USDC", "FDUSD", "TUSD", "USDP", "DAI", "USDE",
    "USDS", "BUSD", "EUR", "TRY"
}
session = requests.Session()
session.headers.update({"User-Agent": "TARAMA16-Futures/8.0"})
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")


def api_get(path, params=None):
    url = FUTURES_BASE + path
    response = session.get(url, params=params, timeout=25)
    response.raise_for_status()
    return response.json()


def telegram_send(message):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        logging.warning("Telegram token/chat ID eksik; mesaj gönderilmedi.")
        return False
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        response = session.post(
            url,
            data={
                "chat_id": TELEGRAM_CHAT_ID,
                "text": message,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=25,
        )
        response.raise_for_status()
        result = response.json()
        if not result.get("ok"):
            raise RuntimeError(str(result))
        return True
    except Exception as exc:
        logging.error("Telegram gönderim hatası: %s", exc)
        return False


def get_symbols():
    info = api_get("/fapi/v1/exchangeInfo")
    symbols = []
    for item in info.get("symbols", []):
        if (
            item.get("status") == "TRADING"
            and item.get("contractType") == "PERPETUAL"
            and item.get("quoteAsset") == "USDT"
            and item.get("marginAsset") == "USDT"
            and item.get("baseAsset") not in STABLE_BASES
        ):
            symbols.append(item["symbol"])
    return symbols


def get_top_symbols(symbols):
    allowed = set(symbols)
    tickers = api_get("/fapi/v1/ticker/24hr")
    volumes = {}
    for item in tickers:
        symbol = item.get("symbol")
        if symbol in allowed:
            try:
                volumes[symbol] = float(item.get("quoteVolume", 0))
            except (TypeError, ValueError):
                continue
    ranked = sorted(volumes, key=volumes.get, reverse=True)
    return ranked[:TOP_SYMBOLS]


def get_klines(symbol, interval, limit=200):
    data = api_get(
        "/fapi/v1/klines",
        {"symbol": symbol, "interval": interval, "limit": limit},
    )
    columns = [
        "open_time", "open", "high", "low", "close", "volume",
        "close_time", "quote_volume", "trades", "taker_base",
        "taker_quote", "ignore",
    ]
    df = pd.DataFrame(data, columns=columns)
    for col in ["open", "high", "low", "close", "volume"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["open_time"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
    df["close_time"] = pd.to_datetime(df["close_time"], unit="ms", utc=True)
    # Son satır çoğu zaman hâlâ oluşan mumdur; daima çıkar.
    if len(df) > 1:
        df = df.iloc[:-1].copy()
    return df.reset_index(drop=True)


def calculate_indicators(df):
    df = df.copy()
    close = df["close"]

    df["ema20"] = close.ewm(span=20, adjust=False).mean()
    df["ema50"] = close.ewm(span=50, adjust=False).mean()

    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    df["rsi"] = 100 - (100 / (1 + rs))

    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    df["macd"] = ema12 - ema26
    df["macd_signal"] = df["macd"].ewm(span=9, adjust=False).mean()
    df["macd_hist"] = df["macd"] - df["macd_signal"]

    lowest = df["rsi"].rolling(14).min()
    highest = df["rsi"].rolling(14).max()
    raw_stoch = 100 * (df["rsi"] - lowest) / (highest - lowest).replace(0, np.nan)
    df["stoch_k"] = raw_stoch.rolling(3).mean()
    df["stoch_d"] = df["stoch_k"].rolling(3).mean()

    df["volume_avg"] = df["volume"].rolling(20).mean()
    return df


def get_trend(df):
    if len(df) < 60:
        return False, False
    df = calculate_indicators(df)
    last = df.iloc[-1]
    long_ok = last["close"] > last["ema20"] > last["ema50"]
    short_ok = last["close"] < last["ema20"] < last["ema50"]
    return bool(long_ok), bool(short_ok)


def get_daily_pivot(symbol):
    # Son kapanmış günlük mumdan klasik Pivot, S1/R1 hesaplanır.
    df = get_klines(symbol, "1d", 5)
    if len(df) < 2:
        return None
    prev = df.iloc[-1]
    high, low, close = float(prev["high"]), float(prev["low"]), float(prev["close"])
    pivot = (high + low + close) / 3
    return {
        "p": pivot,
        "r1": 2 * pivot - low,
        "s1": 2 * pivot - high,
    }


def get_funding_rate(symbol):
    try:
        data = api_get("/fapi/v1/premiumIndex", {"symbol": symbol})
        return float(data.get("lastFundingRate", 0)) * 100
    except Exception as exc:
        logging.warning("%s funding alınamadı: %s", symbol, exc)
        return None


def analyze_symbol(symbol, btc_long, btc_short):
    try:
        # Her coin için 1H sinyal ve 4H ana trend kontrolü
        h1 = calculate_indicators(get_klines(symbol, "1h", 200))
        h4 = get_klines(symbol, "4h", 100)
        if len(h1) < 60 or len(h4) < 60:
            return None

        last = h1.iloc[-1]
        prev = h1.iloc[-2]
        h4_long, h4_short = get_trend(h4)

        required = ["rsi", "ema20", "ema50", "macd", "macd_signal",
                    "macd_hist", "stoch_k", "stoch_d", "volume_avg"]
        if any(pd.isna(last[x]) for x in required):
            return None

        long_score = 0
        short_score = 0
        long_reasons, short_reasons = [], []

        # 4H ana trend filtresi: ters yönde sinyal üretme.
        if h4_long and not btc_short:
            long_score += 2
            long_reasons.append("4H ana trend yukarı")
        if h4_short and not btc_long:
            short_score += 2
            short_reasons.append("4H ana trend aşağı")

        # 1H RSI koşulları
        if 35 <= last["rsi"] <= 55 and last["rsi"] > prev["rsi"]:
            long_score += 1
            long_reasons.append("1H RSI toparlanıyor (35-55)")
        if 45 <= last["rsi"] <= 68 and last["rsi"] < prev["rsi"]:
            short_score += 1
            short_reasons.append("1H RSI aşağı dönüyor (45-68)")

        # EMA trend ve kapanış konumu
        if last["close"] > last["ema20"] and last["ema20"] > last["ema50"]:
            long_score += 1
            long_reasons.append("1H fiyat > EMA20 > EMA50")
        if last["close"] < last["ema20"] and last["ema20"] < last["ema50"]:
            short_score += 1
            short_reasons.append("1H fiyat < EMA20 < EMA50")

        # MACD yönü / histogram momentumu
        if last["macd"] > last["macd_signal"] and last["macd_hist"] > prev["macd_hist"]:
            long_score += 1
            long_reasons.append("MACD alım momentumu güçleniyor")
        if last["macd"] < last["macd_signal"] and last["macd_hist"] < prev["macd_hist"]:
            short_score += 1
            short_reasons.append("MACD satış momentumu güçleniyor")

        # Stoch RSI kesişimi; aşırı alım/satım tek başına sinyal değildir.
        bullish_cross = prev["stoch_k"] <= prev["stoch_d"] and last["stoch_k"] > last["stoch_d"]
        bearish_cross = prev["stoch_k"] >= prev["stoch_d"] and last["stoch_k"] < last["stoch_d"]
        if bullish_cross and last["stoch_k"] < 40:
            long_score += 1
            long_reasons.append("Stoch RSI aşağı bölgede yukarı kesişti")
        if bearish_cross and last["stoch_k"] > 60:
            short_score += 1
            short_reasons.append("Stoch RSI yukarı bölgede aşağı kesişti")

        # Kapanmış mumdaki hacim teyidi
        volume_strong = (
            pd.notna(last["volume_avg"])
            and last["volume_avg"] > 0
            and last["volume"] >= last["volume_avg"] * VOLUME_MULTIPLIER
        )
        if volume_strong and last["close"] > last["open"]:
            long_score += 1
            long_reasons.append("Yükseliş mumunda hacim güçlü")
        if volume_strong and last["close"] < last["open"]:
            short_score += 1
            short_reasons.append("Düşüş mumunda hacim güçlü")

        # Günlük Pivot konumu ve kırılım teyidi
        pivot = get_daily_pivot(symbol)
        if pivot:
            if last["close"] > pivot["p"]:
                long_score += 1
                long_reasons.append("Fiyat günlük Pivot üzerinde")
            if last["close"] < pivot["p"]:
                short_score += 1
                short_reasons.append("Fiyat günlük Pivot altında")

        # BTC 4H filtresi
        if btc_short:
            long_score = -99
            long_reasons = []
        if btc_long:
            short_score = -99
            short_reasons = []

        # İlgili 4H coin trendi yoksa sinyal verme
        if not h4_long:
            long_score = -99
            long_reasons = []
        if not h4_short:
            short_score = -99
            short_reasons = []

        funding = get_funding_rate(symbol) if max(long_score, short_score) >= MIN_SCORE - 1 else None

        return {
            "symbol": symbol,
            "price": float(last["close"]),
            "rsi": float(last["rsi"]),
            "long_score": int(long_score),
            "short_score": int(short_score),
            "funding": funding,
            "candle_time": last["open_time"],
            "pivot": pivot,
            "long_reasons": long_reasons,
            "short_reasons": short_reasons,
        }
    except Exception as exc:
        logging.warning("%s analiz hatası: %s", symbol, exc)
        return None


def format_signal(item, direction):
    is_long = direction == "LONG"
    score = item["long_score"] if is_long else item["short_score"]
    reasons = item["long_reasons"] if is_long else item["short_reasons"]
    title = "🟢 GÜÇLÜ LONG ADAYI" if is_long else "🔴 GÜÇLÜ SHORT ADAYI"

    funding = item["funding"]
    if funding is None:
        funding_text = "Funding: alınamadı"
    elif funding >= 0.05:
        funding_text = f"Funding: {funding:.4f}% — Long tarafı kalabalık olabilir"
    elif funding <= -0.05:
        funding_text = f"Funding: {funding:.4f}% — Short tarafı kalabalık olabilir"
    else:
        funding_text = f"Funding: {funding:.4f}% — Dengeli"

    pivot = item["pivot"]
    pivot_text = (
        f"Pivot: {pivot['p']:.8g} | S1: {pivot['s1']:.8g} | R1: {pivot['r1']:.8g}"
        if pivot else "Pivot: alınamadı"
    )

    lines = [
        f"<b>{title}</b>",
        "",
        "<b>Piyasa:</b> Binance USDT-M Perpetual",
        f"<b>Coin:</b> {item['symbol']}",
        f"<b>Skor:</b> {score}/8",
        f"<b>Fiyat:</b> {item['price']:.8g}",
        f"<b>RSI (1H):</b> {item['rsi']:.2f}",
        funding_text,
        pivot_text,
        "",
        "<b>Sinyal nedenleri:</b>",
    ]
    lines.extend(f"• {reason}" for reason in reasons)
    lines.extend([
        "",
        f"<b>Kapanmış 1H mum:</b> {item['candle_time'].strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "⚠️ Teknik tarama uyarısıdır; işlem emri değildir. Kaldıraç ve risk kararını kullanıcı verir.",
    ])
    return "\n".join(lines)


def main():
    logging.info("=" * 55)
    logging.info("TARAMA16 BINANCE FUTURES BASLIYOR")
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        logging.warning("Telegram bilgileri eksik; tarama yapılır ancak mesaj gönderilemez.")

    symbols = get_symbols()
    logging.info("USDT-M perpetual coin sayısı: %d", len(symbols))
    top_symbols = get_top_symbols(symbols)
    logging.info("24 saatlik hacme göre ilk %d coin taranacak.", len(top_symbols))

    btc_4h = get_klines("BTCUSDT", "4h", 100)
    btc_long, btc_short = get_trend(btc_4h)
    logging.info("BTC 4H ana trend: LONG=%s SHORT=%s", btc_long, btc_short)

    long_candidates, short_candidates = [], []
    for index, symbol in enumerate(top_symbols, start=1):
        logging.info("[%d/%d] %s", index, len(top_symbols), symbol)
        result = analyze_symbol(symbol, btc_long, btc_short)
        if result is not None:
            if result["long_score"] >= MIN_SCORE:
                long_candidates.append(result)
            if result["short_score"] >= MIN_SCORE:
                short_candidates.append(result)
        # API isteklerini kontrollü aralıklarla gönder.
        time.sleep(0.12)

    long_candidates.sort(key=lambda x: x["long_score"], reverse=True)
    short_candidates.sort(key=lambda x: x["short_score"], reverse=True)

    logging.info("LONG adayları: %d", len(long_candidates))
    logging.info("SHORT adayları: %d", len(short_candidates))

    sent = 0
    for item in long_candidates[:MAX_LONG_ALERTS]:
        if telegram_send(format_signal(item, "LONG")):
            sent += 1
        time.sleep(0.3)

    for item in short_candidates[:MAX_SHORT_ALERTS]:
        if telegram_send(format_signal(item, "SHORT")):
            sent += 1
        time.sleep(0.3)

    logging.info("Gönderilen Telegram sinyali: %d", sent)
    logging.info("TARAMA16 FUTURES TARAMASI TAMAMLANDI.")


if __name__ == "__main__":
    main()
