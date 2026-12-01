"""
Offline test: replaces HTTP calls with synthetic responses that mimic each
source's real format, then runs the full pipeline into a temp folder.
Values are FAKE and only exercise parsing, derivation and verification logic.

Run:  python tests/test_offline.py
"""
import json
import math
import random
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_data as fd  # noqa: E402

random.seed(1)


class Resp:
    def __init__(self, text=None, js=None, content=None, url=""):
        self._js, self.url, self.status_code = js, url, 200
        self.text = text if text is not None else (json.dumps(js) if js is not None else "")
        self.content = content if content is not None else self.text.encode("utf-8")

    def json(self):
        return self._js if self._js is not None else json.loads(self.text)


def months(start, end):
    d = date(start.year, start.month, 1)
    while d <= end:
        yield d
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)


def sgs_value(code, d):
    t = (d - date(2000, 1, 1)).days / 365
    return {433: 0.4 + 0.3 * math.sin(t), 1: 3 + t * 0.1 + 0.2 * math.sin(d.toordinal() / 9),
            13522: 4.63, 29042: 150 + 30 * math.sin(t / 2), 13762: 60 + t}[code]


def fake_get(url, params=None, timeout=0, tries=0):
    params = params or {}
    if "api.bcb.gov.br" in url:
        code = int(url.split("sgs.")[1].split("/")[0])
        if "ultimos" in url:
            last = date.today().replace(day=1) - timedelta(days=40)
            d = date(last.year, last.month, 1) if code != 1 else date.today()
            if code == 13522:
                m = [(x.isoformat(), round(sgs_value(433, x), 2)) for x in months(date(1999, 1, 1), d)]
                return Resp(js=[{"data": d.strftime("%d/%m/%Y"), "valor": f"{fd.yoy_from_monthly_pct(m)[-1][1]:.2f}"}])
            return Resp(js=[{"data": d.strftime("%d/%m/%Y"), "valor": f"{sgs_value(code, d):.2f}"}])
        s = datetime.strptime(params["dataInicial"], "%d/%m/%Y").date()
        e = datetime.strptime(params["dataFinal"], "%d/%m/%Y").date()
        last_pub = date.today().replace(day=1) - timedelta(days=40)
        rows = []
        if code == 1:
            d = s
            while d <= min(e, date.today()):
                if d.weekday() < 5:
                    rows.append({"data": d.strftime("%d/%m/%Y"), "valor": f"{sgs_value(1, d):.4f}"})
                d += timedelta(days=1)
        else:
            for d in months(s, min(e, last_pub)):
                rows.append({"data": d.strftime("%d/%m/%Y"), "valor": f"{sgs_value(code, d):.2f}"})
        return Resp(js=rows)
    if "apisidra" in url:
        header = {"V": "Valor", "D3C": "Período (Código)"}
        if "/t/5932/" in url:
            per = [f"{y}0{q}" for y in range(1996, 2027) for q in range(1, 5) if (y, q) <= (2026, 2)]
            val = lambda i: f"{2 + math.sin(i / 3):.1f}"
        else:
            per = [f"{y}{m:02d}" for y in range(2012, 2027) for m in range(1, 13) if (y, m) >= (2012, 3) and (y, m) <= (2026, 10)]
            val = lambda i: f"{8 + 3 * math.sin(i / 20):.1f}"
        rows = [{"V": val(i), "D3C": p} for i, p in enumerate(per)]
        if "last%201" in url:
            rows = rows[-1:]
        return Resp(js=[header] + rows)
    if "fred.stlouisfed.org" in url:
        sid, cosd = params["id"], params.get("cosd", "1990-01-01")
        lines = ["observation_date," + sid]
        for i, d in enumerate(months(date(1990, 1, 1), date(2026, 9, 1))):
            if d.isoformat() < cosd:
                continue
            v = {"CPIAUCSL": 130 * 1.0022 ** i}.get(sid, 50 + 40 * math.sin(i / 15) + i * 0.1)
            lines.append(f"{d.isoformat()},{v:.6f}")
        return Resp(text="\n".join(lines))
    if "tesourotransparente" in url:
        lines = ["Tipo Titulo;Data Vencimento;Data Base;Taxa Compra Manha;Taxa Venda Manha;PU Compra Manha;PU Venda Manha;PU Base Manha"]
        d = date(2005, 1, 3)
        while d <= date.today() - timedelta(days=1):
            if d.weekday() < 5:
                for mat_year in range(2008, 2040, 2):
                    mat = date(mat_year, 1, 1)
                    if mat > d:
                        r = 11 + 2 * math.sin(d.toordinal() / 400) + (mat_year % 7) * 0.05
                        lines.append(f"Tesouro Prefixado com Juros Semestrais;{mat:%d/%m/%Y};{d:%d/%m/%Y};{r:.2f}".replace(".", ",")
                                     + ";0,00;1.000,00;0,00;0,00")
                lines.append(f"Tesouro Selic;01/03/2029;{d:%d/%m/%Y};0,05;0,07;15.000,10;15.000,00;15.000,00")
            d += timedelta(days=3)
        return Resp(content="\n".join(lines).encode("latin-1"))
    if "cpc.ncep.noaa.gov" in url:
        seas = list(fd.SEASON_CENTER)
        lines = ["SEAS  YR   TOTAL   ANOM"]
        for y in range(1950, 2027):
            for i, s in enumerate(seas):
                if y == 2026 and i > 8:
                    break
                lines.append(f"  {s} {y}  27.00  {1.5 * math.sin((y * 12 + i) / 18):5.2f}")
        return Resp(text="\n".join(lines))
    if "open-meteo" in url:
        s = date.fromisoformat(params["start_date"])
        e = date.fromisoformat(params["end_date"])
        t, pr, tm = [], [], []
        d = s
        while d <= e:
            t.append(d.isoformat())
            recent = (date.today() - d).days < 6
            pr.append(None if recent else round(abs(5 * math.sin(d.toordinal() / 30 + params["latitude"])), 1))
            tm.append(None if recent else round(24 + 3 * math.sin(d.toordinal() / 58), 1))
            d += timedelta(days=1)
        return Resp(js={"daily": {"time": t, "precipitation_sum": pr, "temperature_2m_mean": tm}})
    raise AssertionError("unexpected URL " + url)


def main():
    fd.get = fake_get
    tmp = Path(tempfile.mkdtemp())
    fd.DATA_DIR, fd.DATA_FILE, fd.LOG_FILE = tmp, tmp / "data.json", tmp / "refresh_log.json"
    rc = fd.main()
    data = json.loads(fd.DATA_FILE.read_text())
    assert rc == 0
    bad = {k: v for k, v in data["refresh_status"].items() if v != "ok"}
    assert not bad, bad
    assert len(data["series"]) == 13
    rer = [v for _, v in data["series"]["rer"]["data"]]
    print("RER mean of shown window:", round(sum(rer) / len(rer), 1))
    print("OK - written to", fd.DATA_FILE)
    return fd.DATA_FILE


if __name__ == "__main__":
    main()
