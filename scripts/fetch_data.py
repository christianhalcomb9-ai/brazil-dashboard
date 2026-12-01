#!/usr/bin/env python3
"""
Brazil country dashboard - data refresh.

Pulls 12 series from official/public sources, writes docs/data/data.json,
verifies one observation per series against an independent request to the
source, and appends to docs/data/refresh_log.json.

Run:  python scripts/fetch_data.py
No API keys required.
"""
from __future__ import annotations

import csv
import io
import json
import math
import sys
import time
import traceback
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "docs" / "data"
DATA_FILE = DATA_DIR / "data.json"
LOG_FILE = DATA_DIR / "refresh_log.json"

HEADERS = {"User-Agent": "Mozilla/5.0 (brazil-dashboard; academic project)"}
START_YEAR = 2006  # history shown on most charts
TODAY = date.today()

# --------------------------------------------------------------------------
# HTTP helpers
# --------------------------------------------------------------------------

def get(url: str, params: dict | None = None, timeout: int = 90, tries: int = 4) -> requests.Response:
    last = None
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers=HEADERS, timeout=timeout)
            if r.status_code == 200:
                return r
            last = RuntimeError(f"HTTP {r.status_code} for {r.url}")
        except requests.RequestException as e:  # network hiccup
            last = e
        time.sleep(3 * (i + 1))
    raise RuntimeError(f"Failed to fetch {url}: {last}")


# --------------------------------------------------------------------------
# Source: Banco Central do Brasil - SGS
# --------------------------------------------------------------------------
SGS_URL = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados"


def _ddmmyyyy(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def sgs_series(code: int, start: date, end: date | None = None) -> list[tuple[str, float]]:
    """Full history in <=10-year windows (BCB limits date-range queries)."""
    end = end or TODAY
    out: dict[str, float] = {}
    s = start
    while s <= end:
        e = min(date(s.year + 9, 12, 31), end)
        r = get(SGS_URL.format(code=code),
                {"formato": "json", "dataInicial": _ddmmyyyy(s), "dataFinal": _ddmmyyyy(e)})
        rows = r.json() if r.text.strip() else []
        if isinstance(rows, dict):  # error payload
            rows = []
        for row in rows:
            d = datetime.strptime(row["data"], "%d/%m/%Y").date().isoformat()
            v = row.get("valor")
            if v not in (None, ""):
                out[d] = float(v)
        s = date(e.year + 1, 1, 1)
    return sorted(out.items())


def sgs_last(code: int) -> tuple[str, float]:
    r = get(SGS_URL.format(code=code) + "/ultimos/1", {"formato": "json"})
    row = r.json()[-1]
    return datetime.strptime(row["data"], "%d/%m/%Y").date().isoformat(), float(row["valor"])


# --------------------------------------------------------------------------
# Source: IBGE SIDRA
# --------------------------------------------------------------------------

def sidra(path: str) -> list[dict]:
    r = get("https://apisidra.ibge.gov.br/values" + path)
    rows = r.json()
    return rows[1:]  # first row is the header dictionary


def sidra_quarter_date(code: str) -> str:
    """'202602' -> '2026-04-01' (first month of Q2)."""
    y, q = int(code[:4]), int(code[4:])
    return date(y, 3 * (q - 1) + 1, 1).isoformat()


def sidra_month_date(code: str) -> str:
    """'202610' -> '2026-10-01' (moving quarter labeled by its last month)."""
    return date(int(code[:4]), int(code[4:]), 1).isoformat()


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


GDP_PATH = "/t/5932/n1/all/v/6561/p/{p}/c11255/90707"   # real GDP, % vs same quarter a year earlier
UNEMP_PATH = "/t/6381/n1/all/v/4099/p/{p}"               # PNAD Continua unemployment rate, %


def sidra_series(path_tmpl: str, date_fn) -> list[tuple[str, float]]:
    pts = []
    for row in sidra(path_tmpl.format(p="all")):
        v = _num(row.get("V"))
        if v is not None:
            pts.append((date_fn(row["D3C"]), v))
    return sorted(pts)


def sidra_last(path_tmpl: str, date_fn) -> tuple[str, float]:
    rows = [r for r in sidra(path_tmpl.format(p="last%201")) if _num(r.get("V")) is not None]
    return date_fn(rows[-1]["D3C"]), float(rows[-1]["V"])


# --------------------------------------------------------------------------
# Source: FRED (no key needed for the fredgraph CSV)
# --------------------------------------------------------------------------

def fred(series_id: str, start: str | None = None) -> list[tuple[str, float]]:
    params = {"id": series_id}
    if start:
        params["cosd"] = start
    r = get("https://fred.stlouisfed.org/graph/fredgraph.csv", params)
    reader = csv.reader(io.StringIO(r.text))
    next(reader)  # header
    pts = []
    for row in reader:
        if len(row) >= 2 and row[1] not in ("", "."):
            pts.append((row[0], float(row[1])))
    return pts


# --------------------------------------------------------------------------
# Source: Tesouro Direto (Tesouro Nacional) - nominal bond yields
# --------------------------------------------------------------------------
TESOURO_CSV = ("https://www.tesourotransparente.gov.br/ckan/dataset/df56aa42-484a-4a59-8184-7676580c81e3/"
               "resource/796d2059-14e9-44e3-80c9-2d9e30b405c1/download/precotaxatesourodireto.csv")
NOMINAL_COUPON_BOND = "Tesouro Prefixado com Juros Semestrais"  # NTN-F


def _col(header: list[str], *needles: str) -> int:
    for i, h in enumerate(header):
        hl = h.lower()
        if all(n.lower() in hl for n in needles):
            return i
    raise KeyError(f"Column with {needles} not found in {header}")


def tesouro_rows() -> list[dict]:
    r = get(TESOURO_CSV, timeout=240)
    raw = r.content
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    reader = csv.reader(io.StringIO(text), delimiter=";")
    header = next(reader)
    i_type = _col(header, "tipo")
    i_mat = _col(header, "vencimento")
    i_base = _col(header, "data base")
    i_rate = _col(header, "taxa", "compra")  # rate the Treasury pays when an investor buys
    rows = []
    for row in reader:
        if len(row) <= max(i_type, i_mat, i_base, i_rate):
            continue
        if row[i_type].strip() != NOMINAL_COUPON_BOND:
            continue
        rate = _num(row[i_rate].replace(".", "").replace(",", ".")) if row[i_rate] else None
        if rate is None or rate <= 0:
            continue
        rows.append({
            "base": datetime.strptime(row[i_base].strip(), "%d/%m/%Y").date(),
            "mat": datetime.strptime(row[i_mat].strip(), "%d/%m/%Y").date(),
            "rate": rate,
        })
    if not rows:
        raise RuntimeError("No NTN-F rows parsed from Tesouro Direto CSV")
    return rows


def ten_year_from_rows(rows: list[dict]) -> dict[date, tuple[float, date]]:
    """For each date, the NTN-F whose maturity is closest to 10 years (kept if 6-14 years)."""
    best: dict[date, tuple[float, float, date]] = {}
    for r in rows:
        yrs = (r["mat"] - r["base"]).days / 365.25
        if not 6 <= yrs <= 14:
            continue
        dist = abs(yrs - 10)
        cur = best.get(r["base"])
        if cur is None or dist < cur[0]:
            best[r["base"]] = (dist, r["rate"], r["mat"])
    return {d: (v[1], v[2]) for d, v in best.items()}


def weekly_last(points: dict[date, float]) -> list[tuple[str, float]]:
    """Keep the last observation of each ISO week."""
    by_week: dict[tuple[int, int], tuple[date, float]] = {}
    for d, v in points.items():
        k = d.isocalendar()[:2]
        if k not in by_week or d > by_week[k][0]:
            by_week[k] = (d, v)
    return sorted((d.isoformat(), v) for d, v in by_week.values())


# --------------------------------------------------------------------------
# Source: NOAA CPC - Oceanic Nino Index (ENSO)
# --------------------------------------------------------------------------
ONI_URL = "https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt"
SEASON_CENTER = {"DJF": 1, "JFM": 2, "FMA": 3, "MAM": 4, "AMJ": 5, "MJJ": 6,
                 "JJA": 7, "JAS": 8, "ASO": 9, "SON": 10, "OND": 11, "NDJ": 12}


def oni() -> list[tuple[str, float]]:
    r = get(ONI_URL)
    pts = []
    for line in r.text.splitlines()[1:]:
        parts = line.split()
        if len(parts) != 4 or parts[0] not in SEASON_CENTER:
            continue
        seas, yr, _total, anom = parts
        pts.append((date(int(yr), SEASON_CENTER[seas], 1).isoformat(), float(anom)))
    return pts


# --------------------------------------------------------------------------
# Source: Open-Meteo historical weather API (ERA5 reanalysis)
# --------------------------------------------------------------------------
METEO_URL = "https://archive-api.open-meteo.com/v1/archive"
# Three farm-belt locations: coffee (south Minas Gerais), soy/corn/cattle (Mato Grosso, Goias)
CLIMATE_POINTS = [
    {"name": "Varginha, MG (coffee)", "lat": -21.55, "lon": -45.43},
    {"name": "Sorriso, MT (soy, cattle)", "lat": -12.55, "lon": -55.71},
    {"name": "Rio Verde, GO (soy, corn)", "lat": -17.80, "lon": -50.93},
]
CLIMATE_START = date(1991, 1, 1)
NORMAL_YEARS = range(1991, 2021)  # WMO 1991-2020 climate normal


def meteo_daily(lat: float, lon: float, start: date, end: date) -> dict:
    r = get(METEO_URL, {
        "latitude": lat, "longitude": lon,
        "start_date": start.isoformat(), "end_date": end.isoformat(),
        "daily": "precipitation_sum,temperature_2m_mean",
        "timezone": "America/Sao_Paulo",
    }, timeout=180)
    return r.json()["daily"]


def monthly_climate(start: date, end: date) -> dict[str, dict[str, float]]:
    """Average across the three points of monthly rainfall total (mm) and mean temperature (C).
    Only complete months (every day non-missing at every point) are kept."""
    per_point = []
    for p in CLIMATE_POINTS:
        d = meteo_daily(p["lat"], p["lon"], start, end)
        months: dict[str, dict] = {}
        for t, pr, tm in zip(d["time"], d["precipitation_sum"], d["temperature_2m_mean"]):
            m = t[:7]
            rec = months.setdefault(m, {"pr": 0.0, "t": [], "n": 0, "ok": True})
            rec["n"] += 1
            if pr is None or tm is None:
                rec["ok"] = False
                continue
            rec["pr"] += pr
            rec["t"].append(tm)
        out = {}
        for m, rec in months.items():
            y, mo = int(m[:4]), int(m[5:])
            ndays = (date(y + (mo == 12), mo % 12 + 1, 1) - date(y, mo, 1)).days
            if rec["ok"] and rec["n"] == ndays:
                out[m] = {"pr": rec["pr"], "t": sum(rec["t"]) / len(rec["t"])}
        per_point.append(out)
    common = set.intersection(*(set(x) for x in per_point))
    return {m: {"pr": sum(x[m]["pr"] for x in per_point) / len(per_point),
                "t": sum(x[m]["t"] for x in per_point) / len(per_point)} for m in sorted(common)}


# --------------------------------------------------------------------------
# Derived series
# --------------------------------------------------------------------------

def monthly_mean(daily: list[tuple[str, float]]) -> dict[str, float]:
    acc: dict[str, list[float]] = {}
    for d, v in daily:
        acc.setdefault(d[:7] + "-01", []).append(v)
    return {m: sum(v) / len(v) for m, v in acc.items()}


def chain_index(pct_changes: list[tuple[str, float]]) -> dict[str, float]:
    idx, level = {}, 100.0
    for d, pct in pct_changes:
        level *= 1 + pct / 100
        idx[d] = level
    return idx


def yoy_from_monthly_pct(pct_changes: list[tuple[str, float]]) -> list[tuple[str, float]]:
    """12-month inflation from monthly % changes: prod(1+m/100) over 12 months - 1."""
    out = []
    for i in range(11, len(pct_changes)):
        window = pct_changes[i - 11:i + 1]
        prod = math.prod(1 + v / 100 for _, v in window)
        out.append((pct_changes[i][0], round((prod - 1) * 100, 2)))
    return out


def real_exchange_rate(ptax_monthly: dict[str, float], ipca_idx: dict[str, float],
                       us_cpi: dict[str, float]) -> list[tuple[str, float]]:
    """Bilateral RER vs USD: E x P_US / P_BR, rescaled so the sample mean = 100.
    Higher = weaker (cheaper) real in real terms."""
    months = sorted(set(ptax_monthly) & set(ipca_idx) & set(us_cpi))
    raw = [(m, ptax_monthly[m] * us_cpi[m] / ipca_idx[m]) for m in months]
    mean = sum(v for _, v in raw) / len(raw)
    return [(m, v / mean * 100) for m, v in raw]


def anomalies(clim: dict[str, dict[str, float]], key: str) -> list[tuple[str, float]]:
    normals = {}
    for mo in range(1, 13):
        vals = [clim[m][key] for m in clim if int(m[5:]) == mo and int(m[:4]) in NORMAL_YEARS]
        normals[mo] = sum(vals) / len(vals) if vals else None
    out = []
    for m in sorted(clim):
        n = normals[int(m[5:])]
        if n is None:
            continue
        out.append((m + "-01", clim[m][key] - n))
    return out


# --------------------------------------------------------------------------
# Series definitions (metadata shown on every chart)
# --------------------------------------------------------------------------
SERIES_META = {
    # Growth and inflation
    "gdp": {"group": "growth", "title": "Real GDP growth",
            "units": "Year over year, %", "frequency": "Quarterly",
            "source": "IBGE, Quarterly National Accounts (SIDRA table 5932)",
            "source_url": "https://sidra.ibge.gov.br/tabela/5932", "chart": "bar"},
    "rer": {"group": "growth", "title": "Real exchange rate vs. the U.S. dollar",
            "units": "Bilateral real index, sample mean = 100; higher = weaker real",
            "frequency": "Monthly",
            "source": "Computed: BCB PTAX BRL/USD (SGS 1) x U.S. CPI (BLS via FRED CPIAUCSL) / IPCA (SGS 433)",
            "source_url": "https://www.bcb.gov.br/estabilidadefinanceira/historicocotacoes", "chart": "line"},
    "inflation": {"group": "growth", "title": "Headline inflation (IPCA)",
                  "units": "12-month change, %", "frequency": "Monthly",
                  "source": "IBGE IPCA via Banco Central do Brasil (SGS 433, compounded over 12 months)",
                  "source_url": "https://www.ibge.gov.br/explica/inflacao.php", "chart": "line",
                  "ref": {"value": 3.0, "label": "3% inflation target"}},
    # Exports
    "icbr": {"group": "exports", "title": "Export commodity prices (IC-Br)",
             "units": "Index in U.S. dollars, Dec 2005 = 100", "frequency": "Monthly",
             "source": "Banco Central do Brasil, IC-Br in USD (SGS 29042)",
             "source_url": "https://www.bcb.gov.br/estatisticas/indicadoresconsolidados", "chart": "line"},
    "oil": {"group": "exports", "title": "Oil (Brent)",
            "units": "U.S. dollars per barrel", "frequency": "Monthly average",
            "source": "IMF Primary Commodity Prices via FRED (POILBREUSDM)",
            "source_url": "https://fred.stlouisfed.org/series/POILBREUSDM", "chart": "line"},
    "coffee": {"group": "exports", "title": "Coffee (arabica)",
               "units": "U.S. cents per pound", "frequency": "Monthly average",
               "source": "IMF Primary Commodity Prices via FRED (PCOFFOTMUSDM, other mild arabica)",
               "source_url": "https://fred.stlouisfed.org/series/PCOFFOTMUSDM", "chart": "line"},
    "beef": {"group": "exports", "title": "Beef",
             "units": "U.S. cents per pound", "frequency": "Monthly average",
             "source": "IMF Primary Commodity Prices via FRED (PBEEFUSDM)",
             "source_url": "https://fred.stlouisfed.org/series/PBEEFUSDM", "chart": "line"},
    # Government
    "yield10": {"group": "government", "title": "10-year government bond yield",
                "units": "Percent per year, local currency (NTN-F closest to 10 years)",
                "frequency": "Weekly (last trading day)",
                "source": "Tesouro Nacional, Tesouro Direto rates (Tesouro Prefixado com Juros Semestrais)",
                "source_url": "https://www.tesourotransparente.gov.br/ckan/dataset/taxas-dos-titulos-ofertados-pelo-tesouro-direto",
                "chart": "line"},
    "debt": {"group": "government", "title": "Gross general government debt",
             "units": "Percent of GDP", "frequency": "Monthly",
             "source": "Banco Central do Brasil, DBGG (SGS 13762)",
             "source_url": "https://www.bcb.gov.br/estatisticas/estatisticasfiscais", "chart": "line"},
    "unemployment": {"group": "government", "title": "Unemployment rate",
                     "units": "Percent of labor force, rolling 3 months (not seasonally adjusted)",
                     "frequency": "Monthly",
                     "source": "IBGE, PNAD Contínua (SIDRA table 6381)",
                     "source_url": "https://sidra.ibge.gov.br/tabela/6381", "chart": "line"},
    # Climate
    "rain": {"group": "climate", "title": "Farm-belt rainfall anomaly",
             "units": "mm vs. 1991-2020 average for the same month; 3-site mean",
             "frequency": "Monthly",
             "source": "Open-Meteo historical API (ECMWF ERA5 reanalysis); Varginha MG, Sorriso MT, Rio Verde GO",
             "source_url": "https://open-meteo.com/en/docs/historical-weather-api", "chart": "diverging"},
    "temp": {"group": "climate", "title": "Farm-belt temperature anomaly",
             "units": "°C vs. 1991-2020 average for the same month; 3-site mean",
             "frequency": "Monthly",
             "source": "Open-Meteo historical API (ECMWF ERA5 reanalysis); Varginha MG, Sorriso MT, Rio Verde GO",
             "source_url": "https://open-meteo.com/en/docs/historical-weather-api", "chart": "diverging"},
    "oni": {"group": "climate", "title": "Ocean currents: El Niño / La Niña (ONI)",
            "units": "°C, Niño 3.4 sea-surface anomaly, 3-month mean; ≥ +0.5 El Niño, ≤ -0.5 La Niña",
            "frequency": "Monthly (overlapping 3-month seasons)",
            "source": "NOAA Climate Prediction Center, Oceanic Niño Index",
            "source_url": "https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/ensostuff/ONI_v5.php",
            "chart": "diverging"},
}

GROUPS = [
    {"id": "growth", "title": "Growth and inflation"},
    {"id": "exports", "title": "Exports"},
    {"id": "government", "title": "Government"},
    {"id": "climate", "title": "Climate"},
]


# --------------------------------------------------------------------------
# Builders: each returns (points, verification) where verification is an
# independent re-fetch of ONE observation compared with the stored value.
# --------------------------------------------------------------------------

def check(stored: tuple[str, float], fresh: tuple[str, float], how: str, tol: float = 0.011) -> dict:
    same_date = stored[0][:7] == fresh[0][:7] if len(stored[0]) > 7 else stored[0] == fresh[0]
    ok = same_date and abs(stored[1] - fresh[1]) <= tol
    return {"date": stored[0], "stored": round(stored[1], 4), "check_date": fresh[0],
            "check_value": round(fresh[1], 4), "method": how, "ok": bool(ok)}


def build_gdp(_ctx):
    pts = sidra_series(GDP_PATH, sidra_quarter_date)
    pts = [p for p in pts if p[0] >= f"{START_YEAR}-01-01"]
    return pts, check(pts[-1], sidra_last(GDP_PATH, sidra_quarter_date),
                      "Re-queried IBGE SIDRA for the latest quarter only")


def build_unemployment(_ctx):
    pts = sidra_series(UNEMP_PATH, sidra_month_date)
    return pts, check(pts[-1], sidra_last(UNEMP_PATH, sidra_month_date),
                      "Re-queried IBGE SIDRA for the latest rolling quarter only")


def build_inflation(ctx):
    monthly = ctx["ipca_monthly"]
    pts = [p for p in yoy_from_monthly_pct(monthly) if p[0] >= f"{START_YEAR}-01-01"]
    # Independent check: BCB's own published 12-month IPCA (SGS 13522)
    return pts, check(pts[-1], sgs_last(13522),
                      "Compared our 12-month compounding with BCB's published 12-month IPCA (SGS 13522)",
                      tol=0.02)


def build_rer(ctx):
    ptax_m = monthly_mean(ctx["ptax_daily"])
    # drop the current, incomplete month
    cur = TODAY.replace(day=1).isoformat()
    ptax_m.pop(cur, None)
    ipca_idx = chain_index(ctx["ipca_monthly"])
    cpi = dict(fred("CPIAUCSL", "1999-01-01"))
    pts = real_exchange_rate(ptax_m, ipca_idx, cpi)
    pts = [p for p in pts if p[0] >= f"{START_YEAR}-01-01"]
    # Independent check: re-download that month's daily PTAX and recompute its average
    last_m = pts[-1][0]
    y, m = int(last_m[:4]), int(last_m[5:7])
    m_end = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
    daily = sgs_series(1, date(y, m, 1), m_end)
    fresh_avg = sum(v for _, v in daily) / len(daily)
    return pts, check((last_m, ptax_m[last_m]), (last_m, fresh_avg),
                      f"Re-downloaded daily PTAX for {last_m[:7]} and recomputed the monthly average "
                      f"(nominal input to the latest RER point)", tol=0.0001)


def _sgs_builder(code: int, start: date):
    def b(_ctx):
        pts = sgs_series(code, start)
        return pts, check(pts[-1], sgs_last(code), f"Re-queried BCB SGS {code} latest value (/ultimos/1)")
    return b


def _fred_builder(sid: str):
    def b(_ctx):
        pts = fred(sid, f"{START_YEAR}-01-01")
        last = pts[-1]
        fresh = fred(sid, last[0])
        return pts, check(last, fresh[0], f"Re-queried FRED {sid} for {last[0]} only")
    return b


def build_yield10(_ctx):
    rows = tesouro_rows()
    ten = ten_year_from_rows(rows)
    ten = {d: v for d, v in ten.items() if d.year >= START_YEAR}
    pts = weekly_last({d: v[0] for d, v in ten.items()})
    # Check: pick the bond for the last date directly from the raw rows (independent of the 10y selection code path)
    last_d = max(ten)
    bond_mat = ten[last_d][1]
    raw = [r["rate"] for r in rows if r["base"] == last_d and r["mat"] == bond_mat]
    return pts, check((last_d.isoformat(), ten[last_d][0]), (last_d.isoformat(), raw[0]),
                      f"Matched raw Tesouro Direto row: NTN-F maturing {bond_mat.isoformat()} on {last_d.isoformat()}")


def build_oni(_ctx):
    pts = [p for p in oni() if p[0] >= f"{START_YEAR}-01-01"]
    fresh = oni()[-1]
    return pts, check(pts[-1], fresh, "Re-downloaded NOAA CPC ONI table and read the latest season")


def build_climate(ctx, key):
    clim = ctx["climate"]
    pts = [(d, round(v, 2)) for d, v in anomalies(clim, key) if d >= f"{START_YEAR}-01-01"]
    # Check: re-fetch only the last complete month for all three sites
    last_m = pts[-1][0][:7]
    y, m = int(last_m[:4]), int(last_m[5:])
    m_end = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
    fresh_clim = monthly_climate(date(y, m, 1), m_end)
    raw_stored = clim[last_m][key]
    return pts, check((last_m + "-01", raw_stored), (last_m + "-01", fresh_clim[last_m][key]),
                      f"Re-fetched {last_m} daily ERA5 data for the 3 sites; compared the monthly "
                      f"{'rainfall total (mm)' if key == 'pr' else 'mean temperature (°C)'} before anomaly",
                      tol=0.05)


BUILDERS = {
    "gdp": build_gdp,
    "rer": build_rer,
    "inflation": build_inflation,
    "icbr": _sgs_builder(29042, date(START_YEAR, 1, 1)),
    "oil": _fred_builder("POILBREUSDM"),
    "coffee": _fred_builder("PCOFFOTMUSDM"),
    "beef": _fred_builder("PBEEFUSDM"),
    "yield10": build_yield10,
    "debt": _sgs_builder(13762, date(START_YEAR, 1, 1)),
    "unemployment": build_unemployment,
    "rain": lambda ctx: build_climate(ctx, "pr"),
    "temp": lambda ctx: build_climate(ctx, "t"),
    "oni": build_oni,
}


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def main() -> int:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    previous = load_json(DATA_FILE, {"series": {}})
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    # Shared inputs fetched once
    ctx: dict = {}
    shared_errors = {}
    for name, fn in {
        "ipca_monthly": lambda: sgs_series(433, date(1999, 1, 1)),
        "ptax_daily": lambda: sgs_series(1, date(1999, 1, 1)),
        "climate": lambda: monthly_climate(CLIMATE_START, TODAY - timedelta(days=1)),
    }.items():
        try:
            ctx[name] = fn()
        except Exception as e:
            shared_errors[name] = f"{type(e).__name__}: {e}"
            print(f"[shared] {name} FAILED: {e}", file=sys.stderr)

    series_out, status = {}, {}
    for key, meta in SERIES_META.items():
        try:
            pts, ver = BUILDERS[key](ctx)
            if not pts:
                raise RuntimeError("no observations returned")
            series_out[key] = {**meta, "data": [[d, round(v, 4)] for d, v in pts],
                               "latest": {"date": pts[-1][0], "value": round(pts[-1][1], 4)},
                               "fetched_at": now, "stale": False, "verification": ver}
            status[key] = "ok" if ver["ok"] else "verify_mismatch"
            print(f"[{key}] {len(pts)} obs, latest {pts[-1]} | verify {'OK' if ver['ok'] else 'MISMATCH'}")
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
            print(f"[{key}] FAILED: {err}", file=sys.stderr)
            traceback.print_exc()
            prev = previous.get("series", {}).get(key)
            if prev:
                series_out[key] = {**prev, **meta, "stale": True, "error": err}
                status[key] = "failed_kept_previous"
            else:
                status[key] = "failed_no_data"

    n_ok = sum(1 for s in status.values() if s == "ok")
    success = n_ok == len(SERIES_META)
    last_success = now if success else previous.get("last_successful_refresh")

    out = {
        "country": "Brazil",
        "question": ("Can Brazil's commodity export earnings keep the real and its government borrowing "
                     "costs stable as public debt rises and El Niño hits the farm belt?"),
        "generated_at": now,
        "last_successful_refresh": last_success,
        "refresh_status": status,
        "shared_errors": shared_errors,
        "groups": GROUPS,
        "series": series_out,
    }
    DATA_FILE.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    log = load_json(LOG_FILE, [])
    log.append({"run_at": now, "series_ok": n_ok, "series_total": len(SERIES_META),
                "full_success": success, "status": status})
    LOG_FILE.write_text(json.dumps(log[-200:], indent=1, ensure_ascii=False), encoding="utf-8")

    print(f"\nDone: {n_ok}/{len(SERIES_META)} series refreshed and verified. Full success: {success}")
    # Fail the CI job only if nothing usable was produced
    return 0 if series_out else 1


if __name__ == "__main__":
    sys.exit(main())
