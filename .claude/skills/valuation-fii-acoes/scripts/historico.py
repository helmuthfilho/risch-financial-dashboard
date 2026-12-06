#!/usr/bin/env python3
"""Histórico de fechamentos diários pelas séries históricas oficiais da B3 (COTAHIST).

Uso:
  historico.py PETR4 HGLG11 [--anos 5]
      Primeiro e último pregão, último fechamento, mínima/máxima de 52 semanas
      e fechamento no fim de cada ano do período (sem ajuste de proventos).
  historico.py PETR4 --mensal [--anos 2]
      Fechamento do último pregão de cada mês.

Fonte: https://bvmf.bmfbovespa.com.br/InstDados/SerHist/ (gratuito, sem token).
Arquivos: anual (COTAHIST_AAAAA.ZIP, ~50–110 MB) para anos fechados; mensal
(COTAHIST_MMMAAAA.ZIP, ~9 MB) para meses fechados do ano corrente; diário
(COTAHIST_DDDMMAAAA.ZIP, ~0,4 MB) para o mês corrente. Cada arquivo é
baixado uma vez, reduzido aos fechamentos do mercado à vista (ações, units e
FIIs) num JSON compacto e o ZIP é apagado. Períodos fechados não expiram.

O preço do COTAHIST NÃO é ajustado por proventos, desdobramentos ou
grupamentos: é o preço negociado no dia. Para múltiplos históricos isso é o
certo (preço da época x fundamento da época), desde que a quantidade de
ações seja a da mesma época.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import zipfile
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "analise-fii-acoes" / "scripts"))

from _comum import HttpError, REPO_ROOT, fmt_brl, http_get, print_table, warn  # noqa: E402
from _metodos import parse_cotahist  # noqa: E402

CACHE_DIR = Path(os.environ.get("VALUATION_CACHE_DIR", REPO_ROOT / ".cache" / "valuation-fii-acoes"))
B3 = "https://bvmf.bmfbovespa.com.br/InstDados/SerHist"
DIAS_PARA_AUSENTE = 5  # 404 num dia útil mais velho que isso = feriado (não tenta de novo)

Serie = List[Tuple[int, int]]  # [(AAAAMMDD, centavos)]


def _dir() -> Path:
    p = CACHE_DIR / "b3"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _ausentes() -> set:
    f = _dir() / "ausentes.json"
    return set(json.loads(f.read_text())) if f.exists() else set()


def _marcar_ausente(chave: str) -> None:
    a = _ausentes()
    a.add(chave)
    (_dir() / "ausentes.json").write_text(json.dumps(sorted(a)))


def _extrair(zip_path: Path) -> Dict[str, Serie]:
    out: Dict[str, Serie] = {}
    with zipfile.ZipFile(zip_path) as zf:
        for name in zf.namelist():
            with zf.open(name) as fh:
                for line in fh:
                    r = parse_cotahist(line)
                    if r is not None:
                        out.setdefault(r[1], []).append((r[0], r[2]))
    for s in out.values():
        s.sort()
    return out


def _periodo(chave: str, arquivo: str, permanente_se_404: bool) -> Optional[Dict[str, Serie]]:
    """Fechamentos de um arquivo do COTAHIST (chave = A2024, M2026-11, D2026-12-04); None se não existe."""
    destino = _dir() / f"{chave}.json"
    if destino.exists():
        return {t: [tuple(x) for x in s] for t, s in json.loads(destino.read_text()).items()}  # type: ignore[misc]
    if chave in _ausentes():
        return None
    zip_path = _dir() / arquivo
    try:
        print(f"baixando {arquivo} da B3 (uma vez)...", file=sys.stderr)
        dados = http_get(f"{B3}/{arquivo}", timeout=600)
    except HttpError as e:
        if e.status == 404:
            if permanente_se_404:
                _marcar_ausente(chave)
            return None
        raise
    zip_path.write_bytes(dados)
    try:
        ext = _extrair(zip_path)
    finally:
        zip_path.unlink(missing_ok=True)
    tmp = destino.with_suffix(".tmp")
    tmp.write_text(json.dumps(ext, separators=(",", ":")))
    tmp.replace(destino)
    return ext


def _dias_uteis(inicio: dt.date, fim: dt.date) -> Iterable[dt.date]:
    d = inicio
    while d <= fim:
        if d.weekday() < 5:
            yield d
        d += dt.timedelta(days=1)


def _mes(ano: int, mes: int, hoje: dt.date) -> List[Dict[str, Serie]]:
    """Um mês: arquivo mensal se publicado; senão os diários do mês."""
    if (ano, mes) < (hoje.year, hoje.month):
        m = _periodo(f"M{ano}-{mes:02d}", f"COTAHIST_M{mes:02d}{ano}.ZIP", False)
        if m is not None:
            return [m]
    ini = dt.date(ano, mes, 1)
    fim = min(hoje, (ini + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1))
    out = []
    for d in _dias_uteis(ini, fim):
        velho = (hoje - d).days > DIAS_PARA_AUSENTE
        p = _periodo(f"D{d.isoformat()}", f"COTAHIST_D{d:%d%m%Y}.ZIP", velho)
        if p is not None:
            out.append(p)
    return out


def periodos(desde: dt.date, hoje: Optional[dt.date] = None) -> List[Dict[str, Serie]]:
    hoje = hoje or dt.date.today()
    out: List[Dict[str, Serie]] = []
    for ano in range(desde.year, hoje.year + 1):
        if ano < hoje.year:
            a = _periodo(f"A{ano}", f"COTAHIST_A{ano}.ZIP", False)
            if a is not None:
                out.append(a)
                continue
        ultimo_mes = 12 if ano < hoje.year else hoje.month
        primeiro_mes = desde.month if ano == desde.year else 1
        for mes in range(primeiro_mes, ultimo_mes + 1):
            out.extend(_mes(ano, mes, hoje))
    return out


def fechamentos(tickers: Iterable[str], anos: float = 5) -> Dict[str, Serie]:
    """Série diária de fechamento (centavos) de cada ticker nos últimos `anos` anos."""
    tickers = [t.upper() for t in tickers]
    desde = dt.date.today() - dt.timedelta(days=int(anos * 365.25) + 7)
    corte = int(desde.strftime("%Y%m%d"))
    out: Dict[str, Serie] = {t: [] for t in tickers}
    for per in periodos(desde):
        for t in tickers:
            out[t].extend(x for x in per.get(t, []) if x[0] >= corte)
    for t in tickers:
        out[t] = sorted(set(out[t]))
        if not out[t]:
            warn(f"{t}: sem negócios no COTAHIST no período (ticker novo, renomeado ou sem liquidez)")
    return out


def _fmt_dia(d: int) -> str:
    return f"{d // 10000}-{d // 100 % 100:02d}-{d % 100:02d}"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tickers", nargs="+")
    ap.add_argument("--anos", type=float, default=5)
    ap.add_argument("--mensal", action="store_true", help="fechamento do último pregão de cada mês")
    a = ap.parse_args()
    series = fechamentos(a.tickers, a.anos)
    for t, s in series.items():
        if not s:
            continue
        ult_d, ult_v = s[-1]
        corte52 = int((dt.date.today() - dt.timedelta(days=365)).strftime("%Y%m%d"))
        ano = [v for d, v in s if d >= corte52]
        print(
            f"{t}: {len(s)} pregões de {_fmt_dia(s[0][0])} a {_fmt_dia(ult_d)} | último R$ {fmt_brl(ult_v)} | "
            f"52s: mín R$ {fmt_brl(min(ano))} máx R$ {fmt_brl(max(ano))}"
        )
        chave = (lambda d: d // 100) if a.mensal else (lambda d: d // 10000)
        fim: Dict[int, Tuple[int, int]] = {}
        for d, v in s:
            fim[chave(d)] = (d, v)
        print_table(["Pregão", "Fechamento R$"], [[_fmt_dia(d), fmt_brl(v)] for d, v in fim.values()])
    print("Fonte: B3, séries históricas (COTAHIST); preços não ajustados por proventos/desdobramentos.")


if __name__ == "__main__":
    main()
