"""Loan-book analytics (Epic 6, MVP part): parse, map, clean, tabulate, reconcile.

Amounts are stored as integer AMD (rule 0.3/5).
"""

from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from datetime import date, datetime

from openpyxl import load_workbook

TEMPLATE_FIELDS = [
    "contract_id", "client_id", "nace_code", "sector_label", "product", "segment",
    "outstanding", "undrawn", "collateral_type", "marz", "settlement", "maturity_date",
    "funding_source", "green_flag", "msme_flag", "cba_esg_score",
]
REQUIRED = {"contract_id", "client_id", "outstanding"}
MATURED_RESIDUAL_AMD = 1000  # matured contracts below this residual are treated as zero principal

_ALIASES = {
    "contract_id": ["contract", "contract id", "contract_no", "loan id", "loan_id"],
    "client_id": ["client", "client id", "customer id", "customer_id", "borrower id"],
    "nace_code": ["nace", "nace code"],
    "sector_label": ["sector", "industry"],
    "outstanding": ["outstanding", "balance", "principal", "gross carrying amount", "outstanding amount"],
    "undrawn": ["undrawn", "unused limit"],
    "marz": ["region", "marz", "province"],
    "settlement": ["city", "settlement", "town"],
    "maturity_date": ["maturity", "maturity date"],
    "segment": ["segment", "client type"],
    "funding_source": ["funding", "funding source"],
    "cba_esg_score": ["esg score", "cba esg score", "esg_score"],
}


def read_rows(filename: str, data: bytes) -> tuple[list[str], list[dict]]:
    if filename.lower().endswith((".xlsx", ".xlsm")):
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        it = ws.iter_rows(values_only=True)
        headers = [str(h).strip() if h is not None else "" for h in next(it)]
        rows = [dict(zip(headers, r)) for r in it if any(v is not None for v in r)]
        return headers, rows
    text = data.decode("utf-8-sig", errors="replace")
    dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t") if text.strip() else csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    rows = [dict(r) for r in reader]
    return [h.strip() for h in (reader.fieldnames or [])], rows


def guess_mapping(headers: list[str]) -> dict:
    lower = {h.lower().strip(): h for h in headers}
    out = {}
    for f in TEMPLATE_FIELDS:
        if f in lower:
            out[f] = lower[f]
            continue
        for a in _ALIASES.get(f, []):
            if a in lower:
                out[f] = lower[a]
                break
    return out


def _amount(v) -> int | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return int(round(v))
    s = str(v).replace(" ", "").replace(",", "")
    try:
        return int(round(float(s)))
    except ValueError:
        return None


def _date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if not v:
        return None
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(str(v).strip(), fmt).date()
        except ValueError:
            pass
    return None


def process(rows: list[dict], mapping: dict, horizons: dict, as_of: date, fs_total_loans: int | None,
            tolerance: float = 0.02) -> dict:
    missing = REQUIRED - set(k for k, v in mapping.items() if v)
    if missing:
        raise ValueError(f"Mapping is missing required fields: {', '.join(sorted(missing))}")

    def g(r, f):
        col = mapping.get(f)
        return r.get(col) if col else None

    exceptions = []
    clean = []
    seen = Counter(str(g(r, "contract_id")) for r in rows)
    for i, r in enumerate(rows, start=2):
        cid = str(g(r, "contract_id"))
        amt = _amount(g(r, "outstanding"))
        mat = _date(g(r, "maturity_date"))
        if amt is None:
            exceptions.append({"row": i, "contract_id": cid, "rule": "Unreadable balance", "before": g(r, "outstanding"), "after": 0})
            amt = 0
        if amt < 0:
            exceptions.append({"row": i, "contract_id": cid, "rule": "Balance sign reversed", "before": amt, "after": -amt})
            amt = -amt
        if mat and mat < as_of and 0 < amt < MATURED_RESIDUAL_AMD:
            exceptions.append({"row": i, "contract_id": cid, "rule": "Matured, residual balance set to 0",
                               "before": amt, "after": 0})
            amt = 0
        if seen[cid] > 1:
            exceptions.append({"row": i, "contract_id": cid, "rule": "Duplicate contract ID", "before": cid, "after": cid})
        nace = (str(g(r, "nace_code") or "").strip()) or None
        if not nace:
            exceptions.append({"row": i, "contract_id": cid, "rule": "Missing NACE code", "before": None, "after": "Unclassified"})
        region = (str(g(r, "marz") or "").strip()) or None
        if not region:
            exceptions.append({"row": i, "contract_id": cid, "rule": "Missing location", "before": None, "after": "Unknown"})
        clean.append({
            "contract_id": cid, "client_id": str(g(r, "client_id")), "nace": nace,
            "sector": (str(g(r, "sector_label") or "").strip()) or (nace[:1] if nace else "Unclassified"),
            "segment": (str(g(r, "segment") or "").strip()) or "Unknown",
            "region": region or "Unknown", "amount": amt, "maturity": mat,
            "funding": (str(g(r, "funding_source") or "").strip()) or "Other",
            "esg": str(g(r, "cba_esg_score") or "").strip() or "Unscored",
        })

    total = sum(c["amount"] for c in clean) or 0

    def shares(key):
        acc = defaultdict(int)
        for c in clean:
            acc[c[key]] += c["amount"]
        return sorted(
            [{"label": k, "amount": v, "share": (v / total if total else 0)} for k, v in acc.items()],
            key=lambda x: -x["amount"],
        )

    # maturity buckets by engagement horizons (years)
    short_y = float(horizons.get("short_years", 1))
    med_y = float(horizons.get("medium_years", 5))
    buckets = defaultdict(int)
    for c in clean:
        if not c["maturity"]:
            buckets["No maturity"] += c["amount"]
            continue
        yrs = (c["maturity"] - as_of).days / 365.25
        b = "Short" if yrs <= short_y else ("Medium" if yrs <= med_y else "Long")
        buckets[b] += c["amount"]

    by_client = defaultdict(int)
    for c in clean:
        by_client[c["client_id"]] += c["amount"]
    top = sorted(by_client.values(), reverse=True)
    unclassified = sum(c["amount"] for c in clean if not c["nace"])
    rec = None
    if fs_total_loans:
        diff = total - fs_total_loans
        rec = {"loan_book_total": total, "fs_total": fs_total_loans, "difference": diff,
               "difference_pct": abs(diff) / fs_total_loans, "within_tolerance": abs(diff) / fs_total_loans <= tolerance,
               "tolerance": tolerance}
    tables = {
        "total_outstanding": total,
        "row_count": len(clean),
        "by_sector": shares("sector"),
        "by_segment": shares("segment"),
        "by_region": shares("region"),
        "by_esg_score": shares("esg"),
        "by_funding": shares("funding"),
        "maturity_buckets": [{"label": k, "amount": v, "share": v / total if total else 0} for k, v in buckets.items()],
        "top10_share": sum(top[:10]) / total if total else 0,
        "top20_share": sum(top[:20]) / total if total else 0,
        "unclassified_share": unclassified / total if total else 0,
        "reconciliation": rec,
    }
    return {"total": total, "row_count": len(clean), "exceptions": exceptions, "tables": tables}
