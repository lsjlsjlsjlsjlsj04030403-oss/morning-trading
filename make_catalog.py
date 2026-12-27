import json
import math
import FinanceDataReader as fdr


def clean_val(v):
    if v is None:
        return None
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    return v


def main():
    rows = []
    for market in ("KOSPI", "KOSDAQ"):
        try:
            df = fdr.StockListing(market)
        except Exception as e:
            print(f"[WARN] {market} listing failed: {e}")
            continue

        code_col = "Code" if "Code" in df.columns else ("Symbol" if "Symbol" in df.columns else None)
        name_col = "Name" if "Name" in df.columns else None
        if not code_col or not name_col:
            continue

        for _, r in df.iterrows():
            code = str(r[code_col]).strip()
            name = str(r[name_col]).strip()
            if not code or not name:
                continue
            close = clean_val(r["Close"]) if "Close" in df.columns else None
            chg = clean_val(r["ChagesRatio"]) if "ChagesRatio" in df.columns else (
                clean_val(r["ChangesRatio"]) if "ChangesRatio" in df.columns else None
            )
            rows.append({
                "code": code,
                "name": name,
                "market": market,
                "close": close,
                "change_pct": chg,
            })

    with open("catalog.json", "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2, allow_nan=False)
    print(f"Saved catalog.json: {len(rows)} items")


if __name__ == "__main__":
    main()
