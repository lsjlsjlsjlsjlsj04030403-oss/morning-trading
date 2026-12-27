import datetime as dt
import json
import math
import re
import xml.etree.ElementTree as ET
import requests
import FinanceDataReader as fdr

WATCHLIST = [
    ("005930", "삼성전자", "KOSPI"),
    ("000660", "SK하이닉스", "KOSPI"),
    ("373220", "LG에너지솔루션", "KOSPI"),
    ("035420", "NAVER", "KOSPI"),
    ("005380", "현대차", "KOSPI"),
]

RSS_FEEDS = [
    "https://news.google.com/rss/search?q=%EC%A6%9D%EC%8B%9C+OR+%EA%B2%BD%EC%A0%9C+OR+%EA%B8%88%EB%A6%AC&hl=ko&gl=KR&ceid=KR:ko",
    "https://news.google.com/rss/search?q=stock+market+OR+Fed+OR+economy&hl=en&gl=US&ceid=US:en",
]


def safe_float(v):
    try:
        x = float(v)
        return None if (math.isnan(x) or math.isinf(x)) else round(x, 2)
    except Exception:
        return None


def fetch_news(limit=20):
    items = []
    headers = {"User-Agent": "Mozilla/5.0"}
    for url in RSS_FEEDS:
        try:
            res = requests.get(url, headers=headers, timeout=15)
            res.raise_for_status()
            root = ET.fromstring(res.text)
            for item in root.findall(".//item"):
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                pub = (item.findtext("pubDate") or "").strip()
                if title:
                    items.append({"title": title, "link": link, "published": pub})
                if len(items) >= limit:
                    break
        except Exception as e:
            print(f"[WARN] RSS failed: {e}")
    return items[:limit]


def analyze_direction(news):
    pos_kw = ["상승", "호재", "반등", "랠리", "금리 인하", "surge", "rally", "beat", "cut"]
    neg_kw = ["하락", "악재", "급락", "인플레이션", "관세", "war", "drop", "selloff", "hike"]
    score = 0
    for n in news:
        t = n["title"].lower()
        score += sum(1 for k in pos_kw if k in t)
        score -= sum(1 for k in neg_kw if k in t)

    if score >= 3:
        stance, summary = "위험선호 우위(참고)", "긍정적 거시·증시 헤드라인 비중이 높아 단기 반등·모멘텀 후보 점검이 유리한 구간."
    elif score <= -3:
        stance, summary = "방어적 관망(참고)", "변동성·긴축·지정학 우려가 우세해 추격 매수보다 현금 비중·손절 기준 점검이 우선."
    else:
        stance, summary = "중립·혼조(참고)", "상·하방 재료가 혼재되어 지수보다 실적·수급이 쏠리는 개별 종목 선별이 중요."
    return {"score": score, "stance": stance, "summary": summary}


def fetch_quote(code):
    try:
        df = fdr.DataReader(code)
        if df is None or df.empty:
            return None
        last = df.iloc[-1]
        prev = df.iloc[-2] if len(df) > 1 else last
        close = safe_float(last.get("Close"))
        prev_close = safe_float(prev.get("Close"))
        chg_pct = safe_float(((close - prev_close) / prev_close) * 100) if (close and prev_close) else 0.0
        vol = safe_float(last.get("Volume"))
        prev_vol = safe_float(prev.get("Volume"))
        vol_ratio = safe_float(vol / prev_vol) if (vol and prev_vol) else 1.0

        if chg_pct >= 2.0 and vol_ratio >= 1.3:
            signal = "급등·모멘텀 후보(참고)"
        elif chg_pct <= -2.0:
            signal = "하락 주의·관망(참고)"
        else:
            signal = "관망·분할 점검(참고)"

        return {
            "close": close,
            "change_pct": chg_pct,
            "vol_ratio": vol_ratio,
            "signal": signal,
        }
    except Exception:
        return None


def main():
    now_kst = dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
    news = fetch_news(limit=24)
    direction = analyze_direction(news)

    watchlist = []
    for code, name, market in WATCHLIST:
        q = fetch_quote(code) or {"close": None, "change_pct": 0.0, "vol_ratio": 1.0, "signal": "데이터 대기"}
        watchlist.append({"code": code, "name": name, "market": market, **q})

    scanner = []
    try:
        with open("catalog.json", encoding="utf-8") as f:
            catalog = json.load(f)
        candidates = [x for x in catalog if isinstance(x.get("change_pct"), (int, float))]
        candidates.sort(key=lambda x: abs(x["change_pct"]), reverse=True)
        for x in candidates[:20]:
            pct = safe_float(x["change_pct"]) or 0.0
            scanner.append({
                "code": x["code"],
                "name": x["name"],
                "market": x["market"],
                "close": safe_float(x.get("close")),
                "change_pct": pct,
                "tag": "급등 후보(참고)" if pct >= 5 else ("급락 주의(참고)" if pct <= -5 else "변동성 상위"),
            })
    except Exception as e:
        print(f"[WARN] scanner build failed: {e}")

    payload = {
        "updated_at": now_kst.strftime("%Y-%m-%d %H:%M KST"),
        "disclaimer": "뉴스·가격 지표 기반 참고용 요약이며 투자 자문이나 수익 보장이 아닙니다.",
        "direction": direction,
        "watchlist": watchlist,
        "scanner": scanner,
        "news": news,
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2, allow_nan=False)
    print("Saved data.json")


if __name__ == "__main__":
    main()
