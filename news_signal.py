import json
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path

KST = timezone(timedelta(hours=9))
POS_WORDS = ["수주", "공급계약", "호실적", "실적호조", "흑자", "목표가 상향", "신고가", "승인", "체결", "반등", "상향"]
NEG_WORDS = ["유상증자", "적자", "소송", "리콜", "하향", "과징금", "제재", "감소", "급락", "논란", "지연", "철회"]


def _load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _parse_dt(text: str):
    if not text:
        return None
    try:
        dt = parsedate_to_datetime(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=KST)
        return dt.astimezone(KST)
    except Exception:
        return None


def _fetch_rss(query: str, timeout: int = 6) -> list[dict]:
    q = urllib.parse.quote(f"{query} 주식")
    url = f"https://news.google.com/rss/search?q={q}&hl=ko&gl=KR&ceid=KR:ko"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            xml_bytes = resp.read()
        root = ET.fromstring(xml_bytes)
    except Exception:
        return []

    items = []
    for item in root.findall(".//item")[:15]:
        title = (item.findtext("title") or "").strip()
        pub = _parse_dt((item.findtext("pubDate") or "").strip())
        if title:
            items.append({"title": title, "dt": pub})
    return items


def _score_items(items: list[dict], since_dt):
    filtered = []
    for it in items:
        if since_dt is not None and it["dt"] is not None and it["dt"] < since_dt:
            continue
        filtered.append(it)
    pool = filtered if filtered else items[:5]

    score = 0
    reasons = []
    for it in pool:
        t = it["title"]
        delta = 0
        for w in POS_WORDS:
            if w in t:
                delta += 1
        for w in NEG_WORDS:
            if w in t:
                delta -= 1
        score += delta
        if delta != 0 and len(reasons) < 2:
            reasons.append(t[:60])

    if score >= 2:
        signal = "매수 우위"
    elif score <= -2:
        signal = "매도 주의"
    else:
        signal = "관망"

    return {
        "signal": signal,
        "score": score,
        "count": len(filtered),
        "reasons": reasons or ["직전 갱신 이후 뚜렷한 호재·악재 기사 없음"],
    }


def attach_news_signals(base_dir: Path) -> None:
    data_path = base_dir / "data.json"
    state_path = base_dir / "refresh_state.json"

    data = _load_json(data_path, None)
    if not isinstance(data, dict):
        return

    state = _load_json(state_path, {})
    last_dt = _parse_dt(state.get("last_refresh_at", ""))
    now_dt = datetime.now(KST)

    targets = []
    for key in ("watchlist", "holdings", "movers", "candidates"):
        arr = data.get(key)
        if isinstance(arr, list):
            for row in arr:
                if isinstance(row, dict):
                    targets.append(row)

    cache = {}
    for row in targets:
        name = (row.get("name") or row.get("symbol") or row.get("ticker") or "").strip()
        if not name:
            continue
        clean_name = re.sub(r"\(.*?\)", "", name).strip()
        if clean_name not in cache:
            rss = _fetch_rss(clean_name)
            cache[clean_name] = _score_items(rss, last_dt)
        info = cache[clean_name]
        row["news_signal"] = info["signal"]
        row["news_score"] = info["score"]
        row["news_count"] = info["count"]
        row["news_reasons"] = info["reasons"]

    data["news_window"] = {
        "since": state.get("last_refresh_at") or "초기 실행",
        "until": now_dt.isoformat(),
    }
    data_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    state_path.write_text(json.dumps({"last_refresh_at": now_dt.isoformat()}, ensure_ascii=False), encoding="utf-8")
