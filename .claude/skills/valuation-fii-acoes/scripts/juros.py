#!/usr/bin/env python3
"""Juro real (NTN-B), Selic e IPCA esperado — base das taxas de desconto.

Uso:
  juros.py                     # NTN-B de referência (~10 anos), curva de NTN-B, Selic meta, IPCA esperado 12m
  juros.py --data 2024-06-28   # NTN-B de referência numa data passada

Fontes (oficiais, gratuitas, sem token):
- Tesouro Transparente: preços e taxas históricos do Tesouro Direto
  (CSV único com todo o histórico, ~15 MB; reduzido às NTN-B num JSON).
  Usa "Tesouro IPCA+ com Juros Semestrais" (NTN-B), taxa de compra da manhã
  (o que o investidor recebe ao comprar), com a de venda como reserva.
- Banco Central: SGS série 432 (Selic meta) e Focus (mediana do IPCA
  esperado para os próximos 12 meses, suavizada).

A NTN-B de referência é a de vencimento mais próximo de 10 anos à frente da
data pedida (duration próxima da de ações e FIIs perenes). A NTN-B
normalizada é a mediana diária dessa taxa nos últimos `ntnb_janela_anos`
(premissa): é a usada no custo de capital, para que um pico (ou vale) de
juro real não seja tratado como permanente na perpetuidade.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "analise-fii-acoes" / "scripts"))

from _comum import download_cached, fmt_pct, http_get, is_fresh, print_table, warn  # noqa: E402
from _metodos import mediana, ntnb_referencia  # noqa: E402
from historico import CACHE_DIR  # noqa: E402

TESOURO = (
    "https://www.tesourotransparente.gov.br/ckan/dataset/df56aa42-484a-4a59-8184-7676580c81e3/resource/"
    "796d2059-14e9-44e3-80c9-2d9e30b405c1/download/PrecoTaxaTesouroDireto.csv"
)
SGS_SELIC = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.432/dados/ultimos/1?formato=json"
FOCUS_IPCA_12M = (
    "https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata/ExpectativasMercadoInflacao12Meses"
    "?$top=1&$filter=Indicador%20eq%20'IPCA'%20and%20Suavizada%20eq%20'S'%20and%20baseCalculo%20eq%200"
    "&$orderby=Data%20desc&$format=json&$select=Data,Mediana"
)
NTNB = "Tesouro IPCA+ com Juros Semestrais"
DIA = 24 * 3600

Curvas = Dict[str, List[Tuple[str, float]]]  # data-base ISO -> [(vencimento ISO, taxa %)]


def _br_iso(s: str) -> str:
    d, m, a = s.split("/")
    return f"{a}-{m}-{d}"


def parse_tesouro(texto: str) -> Curvas:
    curvas: Curvas = {}
    for r in csv.DictReader(io.StringIO(texto), delimiter=";"):
        if r.get("Tipo Titulo") != NTNB:
            continue
        taxa = (r.get("Taxa Compra Manha") or "").strip() or (r.get("Taxa Venda Manha") or "").strip()
        if not taxa:
            continue
        t = float(taxa.replace(",", "."))
        if t <= 0:  # título fora de oferta aparece com taxa zerada
            continue
        curvas.setdefault(_br_iso(r["Data Base"]), []).append((_br_iso(r["Data Vencimento"]), t))
    return curvas


def curvas_ntnb() -> Curvas:
    """Curva de NTN-B por data-base (todo o histórico), atualizada uma vez por dia."""
    compacto = CACHE_DIR / "tesouro" / "ntnb.json"
    if is_fresh(compacto, DIA):
        return {k: [tuple(x) for x in v] for k, v in json.loads(compacto.read_text()).items()}  # type: ignore[misc]
    csv_path = download_cached(TESOURO, CACHE_DIR / "tesouro" / "PrecoTaxaTesouroDireto.csv", DIA)
    if csv_path is None:
        raise RuntimeError("CSV do Tesouro Transparente não encontrado")
    curvas = parse_tesouro(csv_path.read_text(encoding="latin-1"))
    compacto.write_text(json.dumps(curvas, separators=(",", ":")))
    csv_path.unlink(missing_ok=True)  # o JSON compacto basta; o CSV é baixado de novo amanhã
    return curvas


def ntnb_em(curvas: Curvas, dia: str, anos: float = 10.0) -> Tuple[Optional[str], Optional[float]]:
    """(data-base usada, taxa fração) da NTN-B de referência no último dia com curva <= `dia`."""
    datas = sorted(d for d in curvas if d <= dia)
    if not datas:
        return None, None
    base = datas[-1]
    return base, ntnb_referencia(curvas[base], base, anos)


def ntnb_normalizada(curvas: Curvas, dia: str, janela_anos: float, anos: float = 10.0) -> Tuple[Optional[float], int]:
    """(mediana, nº de dias) da NTN-B de referência nos `janela_anos` anteriores a `dia`. (None, 0) se janela <= 0 ou sem dados."""
    if janela_anos <= 0:
        return None, 0
    inicio = (dt.date.fromisoformat(dia) - dt.timedelta(days=int(janela_anos * 365.25))).isoformat()
    taxas = [ntnb_referencia(curvas[d], d, anos) for d in curvas if inicio < d <= dia]
    taxas = [t for t in taxas if t is not None]
    return (mediana(taxas), len(taxas)) if taxas else (None, 0)


def selic_meta() -> Optional[float]:
    try:
        return float(json.loads(http_get(SGS_SELIC, timeout=30))[0]["valor"]) / 100
    except Exception as e:  # noqa: BLE001 - informativo; a análise segue sem
        warn(f"Selic indisponível no BCB ({e})")
        return None


def ipca_esperado_12m() -> Tuple[Optional[str], Optional[float]]:
    try:
        v = json.loads(http_get(FOCUS_IPCA_12M, timeout=30))["value"][0]
        return v["Data"], float(v["Mediana"]) / 100
    except Exception as e:  # noqa: BLE001
        warn(f"Focus indisponível no BCB ({e})")
        return None, None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=dt.date.today().isoformat(), help="data (AAAA-MM-DD) da NTN-B de referência")
    ap.add_argument("--janela", type=float, default=5, help="anos da mediana da NTN-B normalizada (padrão 5)")
    a = ap.parse_args()
    curvas = curvas_ntnb()
    base, ref = ntnb_em(curvas, a.data)
    if base is None:
        print("sem curva de NTN-B até essa data (histórico do Tesouro Direto começa em 2002)")
        return
    print(f"NTN-B de referência (~10 anos) em {base}: {fmt_pct(ref, 2)} a.a. acima do IPCA")
    norm, n = ntnb_normalizada(curvas, base, a.janela)
    if norm is not None:
        print(f"NTN-B normalizada (mediana de {a.janela:g} anos, {n} dias): {fmt_pct(norm, 2)}")
    print_table(["Vencimento", "Taxa real"], [[v, fmt_pct(t / 100, 2)] for v, t in sorted(curvas[base])])
    if a.data == dt.date.today().isoformat():
        s = selic_meta()
        d, i = ipca_esperado_12m()
        print(f"Selic meta: {fmt_pct(s, 2)} | IPCA esperado 12m (Focus {d or '-'}): {fmt_pct(i, 2)}")
    print("Fontes: Tesouro Transparente (taxa de compra, manhã), BCB SGS 432 e Focus.")


if __name__ == "__main__":
    main()
