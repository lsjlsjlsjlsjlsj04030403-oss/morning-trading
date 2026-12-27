import json, re, urllib.request
from pathlib import Path

def _http_get_json(url, referer="https://m.stock.naver.com/"):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": referer, "Accept": "application/json, text/plain, */*"})
    try:
        with urllib.request.urlopen(req, timeout=6) as r:
            return json.loads(r.read().decode("utf-8", errors="replace"))
    except Exception:
        return None

def _to_float(val, default=0.0):
    if val is None: return default
    if isinstance(val, (int, float)): return float(val)
    s = re.sub(r"[^0-9.-]", "", str(val))
    try: return float(s) if s else default
    except Exception: return default

def _extract_foreign_1d_from_json(payload):
    keys = ("foreignerpurebuyquant", "foreignpurebuyquant", "frgnpurebuyqty", "foreignnetbuy", "frgnnetbuy", "foreignernetbuyqty")
    def walk(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if any(t in str(k).lower() for t in keys):
                    n = _to_float(v, None)
                    if n is not None: return n
                f = walk(v)
                if f is not None: return f
        elif isinstance(obj, list):
            for it in obj:
                f = walk(it)
                if f is not None: return f
        return None
    return walk(payload)

def _fetch_foreign_1d(code, overrides):
    m = re.search(r"(\d{6})", str(code or ""))
    if not m: return None, "종목코드 없음"
    t = m.group(1)
    if t in overrides:
        n = _to_float(overrides[t], None)
        if n is not None: return n, "수동 파일 반영"
    for u in (f"https://m.stock.naver.com/api/stock/{t}/integration", f"https://m.stock.naver.com/api/stock/{t}/basic", f"https://api.stock.naver.com/stock/{t}/integration"):
        d = _http_get_json(u)
        if d is not None:
            n = _extract_foreign_1d_from_json(d)
            if n is not None: return n, "API 수급 반영"
    return None, "API 미제공"

def _classify_row(row, overrides):
    chg = _to_float(row.get("change_pct") if row.get("change_pct") is not None else row.get("pct"), 0.0)
    vol_ratio = _to_float(row.get("vol_ratio"), 0.0)
    code = row.get("code") or row.get("symbol") or row.get("ticker") or ""
    f1d, src = _fetch_foreign_1d(code, overrides)
    if f1d is not None:
        row["foreign_net_1d"] = f1d
        fn, has_f = f1d, True
    else:
        fn = _to_float(row.get("foreign_net_1d") if row.get("foreign_net_1d") is not None else row.get("foreign_net"), 0.0)
        has_f = False
    has_v = vol_ratio > 0
    eff_v = vol_ratio if has_v else (1.4 if abs(chg) >= 2.0 else (1.1 if abs(chg) >= 0.8 else 0.8))
    if has_f:
        ft = f"외국인 유입 +{int(fn):,}주" if fn > 0 else (f"외국인 이탈 {int(fn):,}주" if fn < 0 else "외국인 순매수 0주")
    else:
        ft = "외국인 수급 미확인"
    if chg >= 1.0 and eff_v >= 1.25 and fn >= 0:
        sig, hint = "진짜 힘 실림", "매수 검토"
    elif chg > 0 and (eff_v < 1.25 or fn < 0):
        sig, hint = "오르는 척", "추격 매수 보류"
    elif chg <= -1.5 and (eff_v >= 1.2 or fn < 0):
        sig, hint = "이탈 주의", "매도·축소 검토"
    else:
        sig, hint = "수급 선반영", "분할 관망"
    notes = [src] + ([] if has_v else ["거래량비율 추정"])
    return {"flow_signal": sig, "action_hint": hint, "foreign_tag": ft, "vol_ratio_used": round(eff_v, 2), "flow_note": " · ".join(notes)}

def attach_flow_signals(base_dir: Path):
    p = base_dir / "data.json"
    if not p.exists(): return
    try: data = json.loads(p.read_text(encoding="utf-8"))
    except Exception: return
    if not isinstance(data, dict): return
    ov_p = base_dir / "foreign_overrides.json"
    overrides = {}
    if ov_p.exists():
        try:
            loaded = json.loads(ov_p.read_text(encoding="utf-8"))
            if isinstance(loaded, dict): overrides = loaded
        except Exception: overrides = {}
    for k in ("watchlist", "holdings", "movers", "candidates"):
        rows = data.get(k)
        if not isinstance(rows, list): continue
        for row in rows:
            if isinstance(row, dict): row.update(_classify_row(row, overrides))
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
