#!/usr/bin/env python3
"""Valuation quantitativo de ações e FIIs: valor justo por vários métodos, preço-teto,
timing por valuation (placar), preço-alvo, gatilhos de revisão e sensibilidade.

Uso:
  valuation.py TAEE11 [--pares TRPL4,CMIG4] [--premissa dy_minimo=8%] [--anos 5] [--tipo acao|fii]
  valuation.py HGLG11 --pares BTLG11,XPLG11 [--classe tijolo|papel|fof|hibrido]

Premissas padrão: bloco ```premissas``` de references/premissas.md; cada
--premissa chave=valor vale só nesta execução (as alteradas saem marcadas).

Coleta (reaproveita os scripts da skill analise-fii-acoes e o cache dela):
- ações: ITR/DFP da CVM (lucro, PL, EBITDA, dívida, FCL, dividendos pagos na
  DFC, quantidade de ações por trimestre), classes/units pelo FCA;
- FIIs: informe mensal da CVM (VP/cota, DY mensal, composição do ativo) e
  avisos de rendimento do FundosNET (rendimento 12m);
- preços: COTAHIST da B3 (histórico) e brapi (preço atual, com o COTAHIST
  de D-1 como reserva); juros: NTN-B do Tesouro Transparente.

Não é recomendação: cada número é o resultado de um método com premissas
declaradas na saída.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Tuple

SKILL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_DIR.parent / "analise-fii-acoes" / "scripts"))

import cvm_cia  # noqa: E402
import cvm_fii  # noqa: E402
from _comum import (  # noqa: E402
    HttpError,
    cache_path,
    cvm_max_age,
    download_cached,
    fmt_brl,
    fmt_mi,
    fmt_num,
    fmt_pct,
    iter_zip_csv,
    only_digits,
    print_table,
    quarter_label,
    to_cents,
    to_ratio,
    warn,
)
from _metodos import (  # noqa: E402
    MIN_PREGOES_CLASSES,
    acoes_por_titulo,
    composicao_unit,
    mediana,
    multiplicador_titulo,
    razoes_preco,
    amostra_semanal,
    aplicar_overrides,
    avaliar,
    classe_fii,
    comparar_ntnb_dia,
    escala_acoes,
    fechamento_em,
    parse_premissas,
    resumo_serie,
    sensibilidade,
)
from historico import fechamentos  # noqa: E402
from juros import curvas_ntnb, ipca_esperado_12m, ntnb_em, ntnb_normalizada, selic_meta  # noqa: E402

DEFASAGEM_DIAS = 45  # ITR sai até 45 dias após o trimestre: o histórico só usa resultado já publicado


def ymd(iso: str) -> int:
    return int(iso[:10].replace("-", ""))


def preco_atual(ticker: str, serie: List[Tuple[int, int]]) -> Tuple[int, str]:
    """Preço (centavos) e fonte: brapi (atraso ~15 min) ou último fechamento do COTAHIST."""
    try:
        from cotacao import cotar

        p = cotar([ticker]).get(ticker.upper(), {}).get("preco_cents")
        if p:
            return p, "brapi"
    except (OSError, HttpError, SystemExit) as e:
        warn(f"brapi indisponível ({e}); usando o último fechamento do COTAHIST")
    if not serie:
        raise SystemExit(f"erro: sem preço para {ticker} (nem brapi nem COTAHIST)")
    d, v = serie[-1]
    return v, f"COTAHIST {d // 10000}-{d // 100 % 100:02d}-{d % 100:02d}"


# ------------------------------------------------------------------ ações


def fca_titulos(cnpj: str) -> Dict[str, Tuple[str, str]]:
    """ticker -> (classe 'on'|'pn'|'unit', composição da unit) dos valores mobiliários em bolsa."""
    ano = dt.date.today().year
    out: Dict[str, Tuple[str, str]] = {}
    for y in (ano, ano - 1):
        z = download_cached(
            f"{cvm_cia.BASE}/DOC/FCA/DADOS/fca_cia_aberta_{y}.zip", cache_path("cvm", "cia", f"fca_cia_aberta_{y}.zip"), cvm_max_age(y)
        )
        if z is None:
            continue
        for r in iter_zip_csv(z, f"fca_cia_aberta_valor_mobiliario_{y}.csv", lambda line: line.startswith(cnpj)):
            t, vm = r.get("Codigo_Negociacao", "").upper(), r.get("Valor_Mobiliario", "")
            if not t or r.get("Data_Fim_Negociacao") or t in out:
                continue
            classe = "unit" if vm.startswith("Units") else "on" if "Ordin" in vm else "pn" if "Prefer" in vm else ""
            if classe:
                out[t] = (classe, r.get("Composicao_BDR_Unit", ""))
        if out:
            break
    return out


def composicao_capital(cnpj: str, anos: List[int]) -> Dict[str, Tuple[int, int]]:
    """Data de referência -> (ON, PN) em circulação (capital integralizado − tesouraria), como informado."""
    linhas: Dict[str, Tuple[int, Tuple[int, int]]] = {}
    for y in anos:
        for doc in ("itr", "dfp"):
            z = cache_path("cvm", "cia", f"{doc}_cia_aberta_{y}.zip")
            if not z.exists():
                continue
            for r in iter_zip_csv(z, f"{doc}_cia_aberta_composicao_capital_{y}.csv", lambda line: line.startswith(cnpj)):
                ver = int(r.get("VERSAO") or 0)
                on = int(r.get("QT_ACAO_ORDIN_CAP_INTEGR") or 0) - int(r.get("QT_ACAO_ORDIN_TESOURO") or 0)
                pn = int(r.get("QT_ACAO_PREF_CAP_INTEGR") or 0) - int(r.get("QT_ACAO_PREF_TESOURO") or 0)
                ref = r["DT_REFER"]
                if on + pn > 0 and (ref not in linhas or ver >= linhas[ref][0]):
                    linhas[ref] = (ver, (on, pn))
    return {k: v for k, (_, v) in sorted(linhas.items())}


def em_ou_antes(dic: Dict[str, object], dia: str):
    chaves = [k for k in dic if k <= dia]
    return dic[max(chaves)] if chaves else None


def dados_empresa(ticker: str, anos: float, historico: bool = True, curvas=None) -> dict:
    ticker = ticker.upper()
    trimestres = int(anos * 4) + 4 if historico else 12
    info, d, _, _ = cvm_cia.load(ticker, trimestres, False)
    ind = cvm_cia.indicadores(d)
    ends: List[str] = ind["ends"]  # type: ignore[assignment]
    last = len(ends) - 1
    ll = [c if c is not None else t for c, t in zip(ind["ll_ctrl"], ind["ll"])]  # type: ignore[arg-type]
    divs = d.serie_por_nome("DFC", r"dividend|juros sobre (o )?capital pr|\bjcp\b", r"n[ãa]o controlador|minorit|recebid", "6.03")
    pagos = [None if divs.get(e) is None else -divs[e] for e in ends]  # type: ignore[operator]
    # PL dos controladores (PL − não controladores), coerente com o lucro dos controladores
    minor = d.saldo_por_nome("BPP", r"n[ãa]o controlador", prefixo="2.", nivel=3, pai=r"^patrim[ôo]nio l[íi]quido")
    pl = [None if v is None else v - (minor.get(e) or 0) for e, v in zip(ends, ind["pl"])]  # type: ignore[call-overload]
    ltm = cvm_cia.ltm
    cnpj = info["CNPJ_CIA"]

    titulos = fca_titulos(cnpj)
    classe, comp = titulos.get(ticker, ("", ""))
    apt = acoes_por_titulo(comp) if classe == "unit" else 1
    on_t = next((t for t, (c, _) in sorted(titulos.items()) if c == "on"), None)
    pn_t = ticker if classe == "pn" else next((t for t, (c, _) in sorted(titulos.items()) if c == "pn"), None)
    series = fechamentos({ticker, *(t for t in (on_t, pn_t) if t)}, anos + 1)
    s_t = series[ticker]

    comp_cap = composicao_capital(cnpj, sorted({int(e[:4]) for e in ends} | {dt.date.today().year}))
    if not comp_cap:
        raise SystemExit(f"erro: {ticker}: composição do capital não encontrada nos ITR/DFP da CVM")

    def px_classe(t: Optional[str], dia: int, por_acao: Optional[int]) -> Optional[int]:
        v = fechamento_em(series[t], dia) if t and t != ticker else None
        return v if v else por_acao

    def valor_mercado(dia: int, on: int, pn: int, por_acao: int) -> int:
        return on * (px_classe(on_t, dia, por_acao) or 0) + pn * (px_classe(pn_t, dia, por_acao) or 0)

    # quantidade às vezes vem em milhares, e a empresa pode trocar de unidade entre períodos
    # (ex.: Bradesco até 2023 em milhares, depois em unidades): decide em cada data de referência
    pl_por_fim = dict(zip(ends, pl))
    fatores: Dict[str, int] = {}
    for ref, (q_on, q_pn) in comp_cap.items():
        px, plv = fechamento_em(s_t, ymd(ref)), em_ou_antes(pl_por_fim, ref)
        if px and plv:
            fatores[ref] = escala_acoes(q_on + q_pn, px // apt, plv)  # type: ignore[arg-type]
    fator = Counter(fatores.values()).most_common(1)[0][0] if fatores else 1
    convertido = False
    for ref in list(comp_cap):
        fator = fatores.get(ref, fator)  # sem preço/PL na data: herda a anterior
        convertido |= fator != 1
        comp_cap[ref] = (comp_cap[ref][0] * fator, comp_cap[ref][1] * fator)

    preco, fonte = preco_atual(ticker, s_t)
    on, pn = list(comp_cap.values())[-1]
    hoje = ymd(dt.date.today().isoformat())
    # classe analisada a preço atual; outras classes no último fechamento (ou o preço por ação da analisada)
    mc = valor_mercado(hoje, on, pn, preco // apt)

    # divisão do valor entre classes pela relação histórica de preço (só pregões da janela)
    corte_cl = ymd((dt.date.today() - dt.timedelta(days=int(anos * 365.25))).isoformat())
    janela = {t: [x for x in s if x[0] >= corte_cl] for t, s in series.items()}
    n_on, n_pn = composicao_unit(comp) if classe == "unit" else (0, 0)
    classes: List[dict] = []
    r_pn_on = r_unit = None
    if on_t and pn_t and on > 0 and pn > 0:
        rz = razoes_preco(janela[pn_t], [(janela[on_t], 1)])
        classes.append({"nome": f"{pn_t}/{on_t}", "razoes": rz})
        if len(rz) >= MIN_PREGOES_CLASSES:
            r_pn_on = mediana([v for _, v in rz])
    if classe == "unit" and (on_t or pn_t):
        comps = [(janela[t], n) for t, n in ((on_t, n_on), (pn_t, n_pn)) if t and n]
        if len(comps) == (n_on > 0) + (n_pn > 0):
            rz = razoes_preco(janela[ticker], comps)
            nome_comp = " + ".join(f"{n} {t}" for t, n in ((on_t, n_on), (pn_t, n_pn)) if t and n)
            classes.append({"nome": f"{ticker}/({nome_comp})", "razoes": rz})
            if len(rz) >= MIN_PREGOES_CLASSES:
                r_unit = mediana([v for _, v in rz])
    mult = multiplicador_titulo(classe or "on", n_on, n_pn, on, pn, r_pn_on, r_unit)
    ajuste_classe = r_pn_on is not None or r_unit is not None
    if classe == "unit" and not ajuste_classe:
        mult = float(apt)

    def ultimos(serie, n):
        v = serie[-n:]
        return sum(v) if len(v) == n and all(x is not None for x in v) else None

    fcl12 = ultimos(ind["fcl"], 12)
    out = {
        "tipo": "acao",
        "ticker": ticker,
        "nome": info.get("DENOM_SOCIAL", ticker),
        "setor": info.get("SETOR_ATIV", ""),
        "financeira": bool(ind["financeira"]),
        "trimestre": quarter_label(ends[last]),
        "preco": preco,
        "preco_fonte": fonte,
        "acoes": on + pn,
        "acoes_por_titulo": apt,
        "mult_titulo": mult,
        "classe": classe or "on",
        "classes": classes,
        "ajuste_classe": ajuste_classe,
        "multi_classe": bool(on_t and pn_t and on > 0 and pn > 0) or classe == "unit",
        "escala_milhares": convertido,
        "valor_mercado": mc,
        "ll_ltm": ltm(ll, last),
        "pl": pl[last],
        "ebitda_ltm": None if ind["financeira"] else ltm(ind["ebitda"], last),  # type: ignore[arg-type]
        "dl": ind["dl"][last],  # type: ignore[index]
        "divida": ind["divida"][last],  # type: ignore[index]
        "div_ltm": ltm(pagos, last),
        "div_36m": ultimos(pagos, 12),
        "fcl_anual": fcl12 // 3 if fcl12 is not None else ltm(ind["fcl"], last),  # type: ignore[arg-type]
        "fcl_janela": "média de 3 anos" if fcl12 is not None else "LTM",
        "hist": {},
    }
    out["multiplos_atuais"] = multiplos(mc, out["ll_ltm"], out["pl"], out["ebitda_ltm"], out["dl"], out["div_ltm"], out["financeira"])
    if not historico:
        return out

    hist: Dict[str, List[float]] = {"pl": [], "pvp": [], "ev_ebitda": [], "dy": []}
    dy36_ntnb: List[Tuple[float, float]] = []  # para o prêmio implícito histórico (Gordon invertido)
    corte = ymd((dt.date.today() - dt.timedelta(days=int(anos * 365.25))).isoformat())
    for dia, px in amostra_semanal([x for x in s_t if x[0] >= corte]):
        iso = f"{dia // 10000}-{dia // 100 % 100:02d}-{dia % 100:02d}"
        publicado = (dt.date.fromisoformat(iso) - dt.timedelta(days=DEFASAGEM_DIAS)).isoformat()
        idx = [i for i, e in enumerate(ends) if e <= publicado]
        cc = em_ou_antes(comp_cap, iso)
        if not idx or not cc:
            continue
        i = idx[-1]
        m = multiplos(
            valor_mercado(dia, cc[0], cc[1], px // apt),
            ltm(ll, i),
            pl[i],
            None if ind["financeira"] else ltm(ind["ebitda"], i),  # type: ignore[arg-type]
            ind["dl"][i],  # type: ignore[index]
            ltm(pagos, i),
            out["financeira"],
        )
        for k, v in m.items():
            if v is not None:
                hist[k].append(v)
        d36 = pagos[i - 11: i + 1] if i >= 11 else []
        mc_sem = valor_mercado(dia, cc[0], cc[1], px // apt)
        if curvas is not None and len(d36) == 12 and all(x is not None for x in d36) and mc_sem:
            _, nt = ntnb_em(curvas, iso)
            if nt is not None:
                dy36_ntnb.append((sum(d36) / 3 / mc_sem, nt))  # type: ignore[arg-type]
    out["hist"] = hist
    out["hist_dy36_ntnb"] = dy36_ntnb
    return out


def multiplos(mc, ll, pl, ebitda, dl, div, financeira) -> Dict[str, Optional[float]]:
    return {
        "pl": mc / ll if ll and ll > 0 else None,
        "pvp": mc / pl if pl and pl > 0 else None,
        "ev_ebitda": (mc + dl) / ebitda if not financeira and ebitda and ebitda > 0 and dl is not None else None,
        "dy": div / mc if div is not None and mc else None,
    }


# ------------------------------------------------------------------ FII

IMOVEIS = ("Direitos_Bens_Imoveis", "Acoes_Sociedades_Atividades_FII")
PAPEL = ("CRI", "CRI_CRA", "LCI", "LCI_LCA", "LIG")


def dados_fii(ticker: str, anos: float, curvas, historico: bool = True, classe: Optional[str] = None) -> dict:
    ticker = ticker.upper()
    g = cvm_fii.resolve(ticker)
    cnpj = g["CNPJ_Fundo_Classe"]
    zips = cvm_fii.recent_zips("mensal", int(anos) + 2 if historico else 1)
    comp = {r["Data_Referencia"]: r for r in cvm_fii.read("mensal", zips, "complemento", cnpj)}
    ap = {r["Data_Referencia"]: r for r in cvm_fii.read("mensal", zips, "ativo_passivo", cnpj)}
    meses = sorted(comp)
    if not meses:
        raise SystemExit(f"erro: {ticker}: sem informe mensal na CVM")
    ult = comp[meses[-1]]
    a = ap.get(meses[-1])
    if classe is None:
        classe = classe_fii(cvm_fii.c(a, *IMOVEIS), cvm_fii.c(a, *PAPEL), cvm_fii.c(a, "FII"))
    serie = fechamentos([ticker], anos + 1.2)[ticker]
    vp = to_cents(ult.get("Valor_Patrimonial_Cotas"))

    # rendimento estimado pela CVM: DY do mês (sobre o PL) × VP/cota, em R$
    rend_est = {
        m: (to_ratio(comp[m].get("Percentual_Dividend_Yield_Mes")) or 0) * (to_cents(comp[m].get("Valor_Patrimonial_Cotas")) or 0) / 100
        for m in meses
    }
    out = {
        "tipo": "fii",
        "ticker": ticker,
        "nome": g.get("Nome_Fundo_Classe", ticker),
        "segmento": g.get("Segmento_Atuacao", ""),
        "classe": classe,
        "mes_informe": meses[-1][:7],
        "vp_cota": vp,
        "hist": {},
    }
    if not historico:
        out["preco"] = serie[-1][1] if serie else None
        return out

    preco, fonte = preco_atual(ticker, serie)
    out.update(preco=preco, preco_fonte=fonte)
    try:
        from proventos import coletar_fii, rendimento_12m

        r12 = rendimento_12m(coletar_fii(ticker, 12))
        if r12["doze_ok"] and r12["rend_12m"]:
            out.update(rend_12m=r12["soma_12m"] / 1e8, rend_fonte=f"avisos FundosNET ({len(r12['rend_12m'])} pagamentos)")
    except (OSError, HttpError, SystemExit) as e:
        warn(f"FundosNET indisponível ({e}); usando o rendimento estimado pelo informe da CVM")
    if "rend_12m" not in out:
        ult12 = meses[-12:]
        out.update(rend_12m=sum(rend_est[m] for m in ult12), rend_fonte=f"estimado CVM (DY mês × VP/cota, {ult12[0][:7]}→{ult12[-1][:7]})")

    hist: Dict[str, List[float]] = {"pvp": [], "spread": []}
    corte = (dt.date.today() - dt.timedelta(days=int(anos * 365.25))).isoformat()
    for i, m in enumerate(meses):
        if m < corte:
            continue
        fim_mes = (dt.date.fromisoformat(m) + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)
        px = fechamento_em(serie, ymd(fim_mes.isoformat()))
        vpm = to_cents(comp[m].get("Valor_Patrimonial_Cotas"))
        if not px:
            continue
        if vpm:
            hist["pvp"].append(px / vpm)
        janela = meses[max(0, i - 11): i + 1]
        _, ntnb = ntnb_em(curvas, fim_mes.isoformat())
        if len(janela) == 12 and ntnb is not None:
            hist["spread"].append(sum(rend_est[x] for x in janela) / (px / 100) - ntnb)
    out["hist"] = hist
    return out


# ------------------------------------------------------------------ saída


def brl(v: Optional[float]) -> str:
    return "-" if v is None else fmt_num(v, 2)


def imprimir(d: dict, prem: Dict[str, float], alteradas: List[str], res: dict, ntnb_info: Tuple[str, float]) -> None:
    hoje = dt.date.today().isoformat()
    print(f"{d['nome']} ({d['ticker']}) — valuation em {hoje}")
    if d["ntnb"] != ntnb_info[1]:
        usada = f" | NTN-B normalizada {fmt_pct(d['ntnb'], 2)} (mediana de {fmt_num(prem['ntnb_janela_anos'], 0)} anos; usada no custo de capital)"
    else:
        usada = " (usada no custo de capital)"
    print(
        f"Preço R$ {fmt_brl(d['preco'])} ({d['preco_fonte']}) | NTN-B ~10 anos do dia {fmt_pct(ntnb_info[1], 2)} ({ntnb_info[0]}){usada} | "
        f"Selic {fmt_pct(selic_meta(), 2)} | IPCA esperado 12m {fmt_pct(ipca_esperado_12m()[1], 2)}"
    )
    if d["tipo"] == "acao":
        apt = d["acoes_por_titulo"]
        m = d["multiplos_atuais"]
        unidade = f" (unit = {apt} ações; valores por unit)" if apt > 1 else ""
        operacional = (
            ""
            if d["financeira"]
            else f" | EBITDA LTM {fmt_mi(d['ebitda_ltm'])} | Dívida líquida {fmt_mi(d['dl'])} | FCL {d['fcl_janela']} {fmt_mi(d['fcl_anual'])}/ano"
        )
        print(
            f"\nBase (CVM até {d['trimestre']}, R$ mi): setor {d['setor'] or '-'}{' | instituição financeira' if d['financeira'] else ''}{unidade}\n"
            f"- Lucro LTM (controladores) {fmt_mi(d['ll_ltm'])} | PL (controladores) {fmt_mi(d['pl'])}{operacional}\n"
            f"- Dividendos+JCP pagos 12m {fmt_mi(d['div_ltm'])} | 36m {fmt_mi(d['div_36m'])} | "
            f"ações em circulação {fmt_num(d['acoes'] / 1e6, 1)} mi{' (CVM informou em milhares em parte do período; convertido)' if d['escala_milhares'] else ''} | "
            f"valor de mercado {fmt_mi(d['valor_mercado'])}\n"
            f"- Múltiplos atuais: P/L {fmt_num(m['pl'], 1)}x | P/VP {fmt_num(m['pvp'], 2)}x | "
            + ("" if d["financeira"] else f"EV/EBITDA {fmt_num(m['ev_ebitda'], 1)}x | ")
            + f"DY aprox. {fmt_pct(m['dy'], 2)}"
        )
        imprimir_classes(d)
    else:
        preco = d["preco"] / 100
        print(
            f"\nBase: classe {d['classe']} (pela composição do ativo; segmento CVM: {d['segmento'] or '-'}) | "
            f"VP/cota R$ {fmt_brl(d['vp_cota'])} (informe {d['mes_informe']}) | P/VP {fmt_num(preco / (d['vp_cota'] / 100), 2) if d['vp_cota'] else '-'}x\n"
            f"- Rendimento 12m R$ {brl(d['rend_12m'])}/cota ({d['rend_fonte']}) | DY 12m no preço atual {fmt_pct(d['rend_12m'] / preco, 2)}"
        )

    print("\nPremissas" + (" (* = alterada nesta análise)" if alteradas else "") + ":")
    print(
        " | ".join(
            f"{k}={fmt_pct(v, 1) if v < 1 and k not in ('dcf_anos', 'janela_anos', 'percentil_saida', 'ntnb_janela_anos') else fmt_num(v, 0)}{'*' if k in alteradas else ''}"
            for k, v in prem.items()
            if relevante(k, d)
        )
    )

    print("\nMétodos (R$ por título):")
    linhas = []
    for mt in res["metodos"]:
        v = mt["valor"]
        linhas.append(
            [
                mt["nome"],
                brl(v),
                brl(v * (1 - res["margem"])) if v else "-",
                mt.get("zona") or "-",
                mt["premissa"] if v else f"n/a: {mt['motivo']}",
            ]
        )
        for rot, sv in mt["detalhe"]:
            linhas.append([f"  ↳ {rot}", brl(sv), "", "", ""])
    print_table(["Método", "Valor justo", f"Teto (−{fmt_pct(res['margem'], 0)})", "Preço atual vs método", "Premissas / motivo"], linhas)

    if not res["faixa"]:
        print("\nNenhum método aplicável com os dados disponíveis.")
        return
    lo, med, hi = res["faixa"]
    print(
        f"\nFaixa de valor justo: R$ {brl(lo)} – {brl(hi)} | referência (mediana) R$ {brl(med)} | "
        f"preço-teto (margem {fmt_pct(res['margem'], 0)}) R$ {brl(res['teto'])} | preço atual R$ {brl(res['preco'])} "
        f"({'desconto' if res['desconto'] < 0 else 'prêmio'} de {fmt_pct(abs(res['desconto']), 1)} sobre a referência)"
    )
    pl = res["placar"]
    n = sum(pl.values())
    print(
        f"Placar ({n} métodos na faixa): {pl['abaixo do teto']} abaixo do teto | "
        f"{pl['entre teto e justo']} entre teto e justo | {pl['acima do justo']} acima do justo"
    )
    imprimir_implicito(res.get("implicito"))

    nomes = {"pl": "P/L", "pvp": "P/VP", "ev_ebitda": "EV/EBITDA", "dy": "DY", "spread": "Spread DY − NTN-B",
             "premio_implicito": "Prêmio implícito s/ NTN-B"}
    atuais = d.get("multiplos_atuais", {})
    if d["tipo"] == "fii" and d.get("vp_cota"):
        atuais = {"pvp": res["preco"] / (d["vp_cota"] / 100), "spread": d["rend_12m"] / res["preco"] - ntnb_info[1]}
    hl = []
    series = dict(d.get("hist") or {})
    imp = res.get("implicito")
    if imp and imp["hist"] and d["tipo"] == "acao":
        series["premio_implicito"] = imp["hist"]
        atuais = {**atuais, "premio_implicito": imp["premio"]}
    for k, serie in series.items():
        if not serie:
            continue
        r = resumo_serie(serie, atuais.get(k))
        pct = k in ("dy", "spread", "premio_implicito")
        f = (lambda x: fmt_pct(x, 2)) if pct else (lambda x: fmt_num(x, 2) + "x" if x is not None else "-")
        hl.append(
            [nomes[k], f(r["atual"]), f(r["p10"]), f(r["p25"]), f(r["mediana"]), f(r["p75"]), f(r["p90"]),
             fmt_num(r["percentil_atual"], 0) if r["percentil_atual"] is not None else "-", str(r["n"])]
        )
    if hl:
        unidade = "semanas" if d["tipo"] == "acao" else "meses"
        print(f"\nHistórico de {int(prem['janela_anos'])} anos ({unidade}; percentil atual = % do histórico abaixo ou igual ao atual):")
        print_table(["Indicador", "Atual", "p10", "p25", "Mediana", "p75", "p90", "Percentil atual", "n"], hl)

    print(
        f"\nAlvos: base (valor justo de referência) R$ {brl(res['alvo_base'])} ({fmt_pct(res['alvo_base'] / res['preco'] - 1, 1)} do preço atual) | "
        f"otimista R$ {brl(res['alvo_otimista'])} ({fmt_pct(res['alvo_otimista'] / res['preco'] - 1, 1)})"
    )
    print("Gatilhos de revisão (alertas, não ordens):")
    print_table(
        ["Gatilho", "Preço R$", "Distância do preço atual"],
        [[g, brl(v), fmt_pct(v / res["preco"] - 1, 1)] for g, v in res["gatilhos"]],
    )

    sens = sensibilidade(d, prem)
    if sens:
        print("\nSensibilidade (cada premissa −1 p.p. → atual → +1 p.p., demais fixas):")
        rows = []
        for s in sens:
            afetados = "; ".join(f"{n} {brl(a)} → {brl(b)} → {brl(c)}" for n, a, b, c in s["metodos"]) or "nenhum método muda"
            r, t = s["referencia"], s["teto"]
            rows.append([s["premissa"], afetados, f"{brl(r[0])} → {brl(r[1])} → {brl(r[2])}", f"{brl(t[0])} → {brl(t[1])} → {brl(t[2])}"])
        print_table(["Premissa", "Métodos afetados (R$)", "Referência", "Preço-teto"], rows)
        print("A referência é a mediana dos métodos: muda pouco quando só um método se move.")
    cmp = comparar_ntnb_dia(d, prem)
    if cmp:
        (a, b) = cmp["ntnb"]
        print(f"\nNTN-B normalizada ({fmt_pct(a, 2)}) → NTN-B do dia ({fmt_pct(b, 2)}) no custo de capital, demais premissas fixas:")
        afetados = "; ".join(f"{n} {brl(x)} → {brl(y)}" for n, x, y in cmp["metodos"]) or "nenhum método muda"
        r, t = cmp["referencia"], cmp["teto"]
        print_table(["Métodos afetados (R$)", "Referência", "Preço-teto"], [[afetados, f"{brl(r[0])} → {brl(r[1])}", f"{brl(t[0])} → {brl(t[1])}"]])

    notas = [
        "Valores = resultado de cada método com as premissas acima; não são recomendação de compra ou venda.",
    ]
    if d["tipo"] == "acao":
        notas.append(
            "Preços históricos do COTAHIST sem ajuste: múltiplos históricos usam preço e fundamento da mesma época "
            f"(resultado do trimestre só a partir de {DEFASAGEM_DIAS} dias após o fim dele, quando já foi publicado)."
        )
        notas.append("Dividendos = caixa pago na DFC (dividendos + JCP brutos), não proventos por data-com.")
        if d.get("ajuste_classe"):
            notas.append(
                "Valor da companhia dividido entre ON, PN e unit pela mediana histórica da relação de preço entre elas "
                "(supõe que a diferença volta ao padrão; mudança estrutural, como unificação de classes ou migração "
                "de segmento, invalida o histórico)."
            )
        elif d.get("multi_classe"):
            notas.append("Valor por ação igual para todas as classes (histórico em comum insuficiente para o ajuste).")
    else:
        notas.append("P/VP histórico = preço do último pregão do mês ÷ VP/cota do informe do mesmo mês (preço sem ajuste).")
        notas.append("Spread histórico usa o rendimento estimado pela CVM (DY do mês × VP/cota) e o preço de fim de mês.")
    print("\nNotas:\n" + "\n".join(f"- {n}" for n in notas))


def pp(x: Optional[float]) -> str:
    return "-" if x is None else f"{fmt_num(x * 100, 2)} p.p."


def imprimir_implicito(imp: Optional[dict]) -> None:
    """Gordon invertido: o que o preço atual embute de retorno e de crescimento."""
    if not imp:
        print("\nRetorno implícito no preço: n/a (sem dividendos/rendimentos)")
        return
    print(
        f"\nRetorno implícito no preço (Gordon invertido; D0 R$ {brl(imp['d0'])}, {imp['janela']}, g {fmt_pct(imp['g'], 1)}):\n"
        f"- k implícito {fmt_pct(imp['k'], 2)} real → prêmio de {pp(imp['premio'])} sobre a NTN-B do dia ({fmt_pct(imp['ntnb_dia'], 2)}); "
        f"premissa: {pp(imp['premio_premissa'])}, k {fmt_pct(imp['k_premissa'], 2)}\n"
        f"- crescimento real perpétuo que o preço atual exige com o k da premissa: {fmt_pct(imp['g_necessario'], 2)}"
    )


def imprimir_classes(d: dict) -> None:
    """Relação de preço entre classes (ON/PN/unit) e o ajuste aplicado ao valor por título."""
    if not d.get("classes"):
        return
    linhas = []
    for c in d["classes"]:
        rz = c["razoes"]
        if not rz:
            linhas.append([c["nome"], "-", "-", "-", "-", "-", "0"])
            continue
        vals = [v for _, v in rz]
        r = resumo_serie(vals, rz[-1][1])
        dia = rz[-1][0]
        linhas.append(
            [
                c["nome"],
                f"{fmt_num(r['atual'], 3)} ({dia // 10000}-{dia // 100 % 100:02d}-{dia % 100:02d})",
                fmt_num(r["p10"], 3),
                fmt_num(r["mediana"], 3),
                fmt_num(r["p90"], 3),
                fmt_num(r["percentil_atual"], 0),
                str(len(rz)),
            ]
        )
    print("\nRelação de preço entre classes (pregões em comum na janela):")
    print_table(["Relação", "Atual", "p10", "Mediana", "p90", "Percentil atual", "Pregões"], linhas)
    media = d["mult_titulo"] / d["acoes_por_titulo"] if d["acoes_por_titulo"] else d["mult_titulo"]
    if d["ajuste_classe"]:
        print(
            f"Valor por título = valor médio por ação × {fmt_num(d['mult_titulo'], 4)} "
            f"({'unit: ' if d['classe'] == 'unit' else ''}{fmt_pct(media - 1, 1)} em relação à média por ação), "
            "dividindo o valor da companhia entre as classes pela mediana histórica da relação de preço."
        )
    else:
        print(
            f"Sem ajuste de classe: menos de {MIN_PREGOES_CLASSES} pregões em comum entre as classes; "
            "valor por ação igual para todas."
        )


def relevante(chave: str, d: dict) -> bool:
    if d["tipo"] == "fii":
        return chave.endswith(d["classe"]) or chave in (
            "margem_seguranca", "janela_anos", "gatilho_acima_justo", "percentil_saida", "ntnb_janela_anos"
        )
    if chave.startswith(("premio_fii", "g_real_fii")):
        return False
    if d["financeira"] and chave.startswith(("dcf_", "spread_divida", "aliquota_ir")):
        return False
    return True


def detectar_tipo(ticker: str) -> str:
    if not ticker.upper().endswith("11"):
        return "acao"
    from cvm_cia import resolve
    import io
    import contextlib

    try:
        with contextlib.redirect_stderr(io.StringIO()):
            resolve(ticker)
        return "acao"  # unit (ex.: TAEE11, KLBN11)
    except SystemExit:
        return "fii"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ticker")
    ap.add_argument("--pares", default="", help="tickers comparáveis separados por vírgula (confirmados com o usuário)")
    ap.add_argument("--premissa", action="append", default=[], help="chave=valor só nesta execução (ex.: dy_minimo=8%%)")
    ap.add_argument("--anos", type=float, default=None, help="janela do histórico (padrão: janela_anos das premissas)")
    ap.add_argument("--tipo", choices=("acao", "fii"), help="força ação/unit ou FII (padrão: detecta)")
    ap.add_argument("--classe", choices=("tijolo", "papel", "fof", "hibrido"), help="força a classe do FII")
    a = ap.parse_args()

    prem = parse_premissas((SKILL_DIR / "references" / "premissas.md").read_text(encoding="utf-8"))
    try:
        prem, alteradas = aplicar_overrides(prem, a.premissa)
    except ValueError as e:
        raise SystemExit(f"erro: {e}")
    if a.anos:
        prem["janela_anos"] = a.anos
    anos = prem["janela_anos"]
    tipo = a.tipo or detectar_tipo(a.ticker)
    pares = [t.strip().upper() for t in a.pares.split(",") if t.strip()]

    curvas = curvas_ntnb()
    base_ntnb, ntnb = ntnb_em(curvas, dt.date.today().isoformat())
    if ntnb is None:
        raise SystemExit("erro: NTN-B indisponível no Tesouro Transparente")
    ntnb_k, _ = ntnb_normalizada(curvas, base_ntnb or dt.date.today().isoformat(), prem.get("ntnb_janela_anos", 0))
    if ntnb_k is None:
        if prem.get("ntnb_janela_anos", 0) > 0:
            warn("sem histórico de NTN-B para normalizar; usando a NTN-B do dia no custo de capital")
        ntnb_k = ntnb

    if tipo == "acao":
        d = dados_empresa(a.ticker, anos, curvas=curvas)
        mult_pares: Dict[str, List[float]] = {"pl": [], "pvp": [], "ev_ebitda": []}
        for t in pares:
            try:
                pd = dados_empresa(t, anos, historico=False)
            except SystemExit as e:
                warn(f"par {t} ignorado (não encontrado na CVM; ticker renomeado ou sem ITR/informe — veja a mensagem acima)")
                continue
            for k in mult_pares:
                v = pd["multiplos_atuais"].get(k)
                if v is not None:
                    mult_pares[k].append(v)
        d["pares"], d["pares_tickers"] = mult_pares, pares
    else:
        d = dados_fii(a.ticker, anos, curvas, classe=a.classe)
        pvps = []
        for t in pares:
            try:
                pd = dados_fii(t, anos, curvas, historico=False)
            except SystemExit as e:
                warn(f"par {t} ignorado (não encontrado na CVM; ticker renomeado ou sem ITR/informe — veja a mensagem acima)")
                continue
            if pd.get("preco") and pd.get("vp_cota"):
                pvps.append(pd["preco"] / pd["vp_cota"])
        d["pares"], d["pares_tickers"] = {"pvp": pvps}, pares
    d["ntnb"], d["ntnb_dia"] = ntnb_k, ntnb

    res = avaliar(d, prem)
    imprimir(d, prem, alteradas, res, (base_ntnb or "", ntnb))


if __name__ == "__main__":
    main()
