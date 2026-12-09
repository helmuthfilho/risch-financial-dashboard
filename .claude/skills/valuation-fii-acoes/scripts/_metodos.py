"""Lógica pura da skill valuation-fii-acoes (sem rede, sem disco): fórmulas de
valuation, estatística das séries históricas, leitura do COTAHIST e das
premissas, e a montagem do resultado (faixa, teto, alvos, gatilhos).

Dinheiro: os dados de entrada chegam em centavos (int). As fórmulas usam
raiz, potência e desconto, que são de ponto flutuante por natureza: o
cálculo intermediário é em float e o resultado é só saída de análise (nada é
persistido), arredondado para centavos na exibição. Ver ADR 0003 e a seção
"Dinheiro" do SKILL.md.

Tudo em termos reais: taxas de desconto = NTN-B (juro real) + prêmio, e
crescimento real. Assim não é preciso projetar inflação.
"""

from __future__ import annotations

import math
import re
from copy import deepcopy
from datetime import date
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

# ------------------------------------------------------------- premissas

PREMISSAS_RX = re.compile(r"```premissas\n(.*?)```", re.S)


def parse_valor(txt: str) -> float:
    """"6%" -> 0.06; "5" -> 5.0; "2,5%" -> 0.025."""
    t = txt.strip().replace(",", ".")
    if t.endswith("%"):
        return float(t[:-1]) / 100
    return float(t)


def parse_premissas(md: str) -> Dict[str, float]:
    """Lê o bloco ```premissas``` de references/premissas.md (linhas `chave = valor  # comentário`)."""
    m = PREMISSAS_RX.search(md)
    if not m:
        raise ValueError("bloco ```premissas``` não encontrado")
    out: Dict[str, float] = {}
    for raw in m.group(1).splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if "=" not in line:
            raise ValueError(f"linha de premissa inválida: {raw!r}")
        k, v = line.split("=", 1)
        out[k.strip()] = parse_valor(v)
    return out


def aplicar_overrides(prem: Dict[str, float], overrides: Iterable[str]) -> Tuple[Dict[str, float], List[str]]:
    """`chave=valor` da linha de comando sobre as premissas padrão. Devolve as chaves alteradas."""
    out = dict(prem)
    alteradas = []
    for o in overrides:
        if "=" not in o:
            raise ValueError(f"premissa '{o}' deve ser chave=valor")
        k, v = o.split("=", 1)
        k = k.strip()
        if k not in out:
            raise ValueError(f"premissa desconhecida '{k}'; válidas: {', '.join(sorted(out))}")
        out[k] = parse_valor(v)
        alteradas.append(k)
    return out, alteradas


# ------------------------------------------------------------- estatística


def quantil(xs: Sequence[float], q: float) -> Optional[float]:
    """Quantil com interpolação linear (q entre 0 e 1)."""
    v = sorted(x for x in xs if x is not None)
    if not v:
        return None
    pos = (len(v) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


def mediana(xs: Sequence[float]) -> Optional[float]:
    return quantil(xs, 0.5)


def media(xs: Sequence[float]) -> Optional[float]:
    v = [x for x in xs if x is not None]
    return sum(v) / len(v) if v else None


def desvio(xs: Sequence[float]) -> Optional[float]:
    v = [x for x in xs if x is not None]
    if len(v) < 2:
        return None
    m = sum(v) / len(v)
    return math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1))


def percentil_de(x: float, xs: Sequence[float]) -> Optional[float]:
    """Em que percentil (0–100) do histórico `x` está: % de observações <= x."""
    v = [y for y in xs if y is not None]
    if not v or x is None:
        return None
    return 100.0 * sum(1 for y in v if y <= x) / len(v)


def resumo_serie(xs: Sequence[float], atual: Optional[float]) -> Dict[str, Optional[float]]:
    return {
        "n": len([x for x in xs if x is not None]),
        "atual": atual,
        "media": media(xs),
        "dp": desvio(xs),
        "p10": quantil(xs, 0.10),
        "p25": quantil(xs, 0.25),
        "mediana": mediana(xs),
        "p75": quantil(xs, 0.75),
        "p90": quantil(xs, 0.90),
        "percentil_atual": percentil_de(atual, xs) if atual is not None else None,
    }


# ------------------------------------------------------------- fórmulas


def bazin(dpa: Optional[float], dy_min: float) -> Optional[float]:
    """Preço que entrega `dy_min` de dividend yield com o dividendo `dpa` (R$/ação por ano)."""
    if dpa is None or dpa <= 0 or dy_min <= 0:
        return None
    return dpa / dy_min


def graham(lpa: Optional[float], vpa: Optional[float]) -> Optional[float]:
    """Número de Graham: raiz(22,5 × LPA × VPA). Só com LPA e VPA positivos."""
    if lpa is None or vpa is None or lpa <= 0 or vpa <= 0:
        return None
    return math.sqrt(22.5 * lpa * vpa)


def gordon(d0: Optional[float], k: float, g: float) -> Optional[float]:
    """Modelo de Gordon: D1 / (k − g), com D1 = D0 × (1 + g). None se g >= k ou D0 <= 0."""
    if d0 is None or d0 <= 0 or g >= k:
        return None
    return d0 * (1 + g) / (k - g)


def pvp_justificado(roe: Optional[float], k: float, g: float) -> Optional[float]:
    """P/VP justo = (ROE − g) / (k − g). None se ROE <= 0 ou g >= k."""
    if roe is None or roe <= 0 or g >= k:
        return None
    return (roe - g) / (k - g)


def k_implicito(d0: Optional[float], preco: Optional[float], g: float) -> Optional[float]:
    """Gordon invertido: retorno real que o preço atual entrega com dividendo D0 crescendo g. k = D0 × (1 + g) ÷ P + g."""
    if d0 is None or d0 <= 0 or preco is None or preco <= 0:
        return None
    return d0 * (1 + g) / preco + g


def g_implicito(d0: Optional[float], preco: Optional[float], k: float) -> Optional[float]:
    """Gordon invertido: crescimento perpétuo que justifica o preço com retorno exigido k. g = (P × k − D0) ÷ (P + D0)."""
    if d0 is None or d0 <= 0 or preco is None or preco <= 0:
        return None
    return (preco * k - d0) / (preco + d0)


def wacc(e: float, d: float, ke: float, kd: float, ir: float) -> float:
    """Custo médio ponderado de capital (D = dívida bruta, kd antes do IR)."""
    if e <= 0:
        return ke
    d = max(d, 0.0)
    return e / (e + d) * ke + d / (e + d) * kd * (1 - ir)


def dcf(fcf0: Optional[float], anos: int, g_explicito: float, g_perpetuo: float, taxa: float) -> Optional[float]:
    """Valor da firma: FCF0 cresce `g_explicito` por `anos` anos, depois perpetuidade a `g_perpetuo`.

    Fluxos anuais, desconto no fim de cada ano. None se FCF0 <= 0 ou taxa <= g_perpetuo.
    """
    if fcf0 is None or fcf0 <= 0 or taxa <= g_perpetuo or anos < 1:
        return None
    vp = 0.0
    fcf = fcf0
    for t in range(1, anos + 1):
        fcf = fcf * (1 + g_explicito)
        vp += fcf / (1 + taxa) ** t
    terminal = fcf * (1 + g_perpetuo) / (taxa - g_perpetuo)
    return vp + terminal / (1 + taxa) ** anos


def zona(preco: float, valor: float, margem: float) -> str:
    if preco <= valor * (1 - margem):
        return "abaixo do teto"
    if preco <= valor:
        return "entre teto e justo"
    return "acima do justo"


# ------------------------------------------------------------- COTAHIST

BDI_ACEITOS = (b"02", b"12")  # 02 = lote padrão (ações, units); 12 = FII


def parse_cotahist(line: bytes) -> Optional[Tuple[int, str, int]]:
    """Linha do COTAHIST (B3, largura fixa) -> (AAAAMMDD, ticker, fechamento em centavos).

    Só mercado à vista (TPMERC 010) e BDI 02/12. PREULT tem 2 casas e vale
    por FATCOT ações (quase sempre 1); o fechamento é dividido por FATCOT com
    arredondamento meio-para-cima, em inteiro.
    """
    if len(line) < 217 or line[:2] != b"01" or line[10:12] not in BDI_ACEITOS or line[24:27] != b"010":
        return None
    try:
        data = int(line[2:10])
        ticker = line[12:24].decode("latin-1").strip()
        preult = int(line[108:121])
        fatcot = int(line[210:217]) or 1
    except ValueError:
        return None
    fech = preult if fatcot == 1 else (2 * preult + fatcot) // (2 * fatcot)
    return data, ticker, fech


def fechamento_em(serie: Sequence[Tuple[int, int]], dia: int) -> Optional[int]:
    """Último fechamento em ou antes de `dia` (AAAAMMDD) numa série ordenada [(dia, centavos)]."""
    lo, hi = 0, len(serie)
    while lo < hi:
        mid = (lo + hi) // 2
        if serie[mid][0] <= dia:
            lo = mid + 1
        else:
            hi = mid
    return serie[lo - 1][1] if lo else None


def amostra_semanal(serie: Sequence[Tuple[int, int]]) -> List[Tuple[int, int]]:
    """Último pregão de cada semana ISO."""
    out: Dict[Tuple[int, int], Tuple[int, int]] = {}
    for d, v in serie:
        dd = date(d // 10000, d // 100 % 100, d % 100)
        out[dd.isocalendar()[:2]] = (d, v)
    return [out[k] for k in sorted(out)]


# ------------------------------------------------------------- composição


def acoes_por_titulo(composicao: str) -> int:
    """"1 ON / 2 PN" -> 3 (ações por unit). Vazio -> 1."""
    nums = [int(n) for n in re.findall(r"(\d+)\s*(?:ON|PN)", composicao or "", re.I)]
    return sum(nums) if nums else 1


def composicao_unit(composicao: str) -> Tuple[int, int]:
    """"1 ON / 2 PN" -> (1, 2): ações ON e PN em cada unit."""
    on = sum(int(n) for n in re.findall(r"(\d+)\s*ON", composicao or "", re.I))
    pn = sum(int(n) for n in re.findall(r"(\d+)\s*PN", composicao or "", re.I))
    return on, pn


MIN_PREGOES_CLASSES = 200  # pregões em comum para confiar na relação de preço entre classes


def razoes_preco(num: Sequence[Tuple[int, int]], den: Sequence[Tuple[Sequence[Tuple[int, int]], int]]) -> List[Tuple[int, float]]:
    """Relação de preço num pregão: num ÷ Σ(peso × den), só nos dias em que todos negociaram.

    Ex.: PN/ON -> razoes_preco(pn, [(on, 1)]); unit/(1 ON + 2 PN) -> razoes_preco(unit, [(on, 1), (pn, 2)]).
    """
    den = [(dict(s), w) for s, w in den if w]
    out = []
    for dia, v in num:
        if all(dia in s for s, _ in den):
            base = sum(s[dia] * w for s, w in den)
            if base > 0 and v > 0:
                out.append((dia, v / base))
    return out


def multiplicador_titulo(
    classe: str, n_on: int, n_pn: int, q_on: int, q_pn: int, r_pn_on: Optional[float], r_unit: Optional[float]
) -> float:
    """Valor do título negociado ÷ valor médio por ação da companhia.

    O valor da companhia (V) é dividido entre as classes pela relação histórica de preço
    r = PN/ON: V = q_on × v_on + q_pn × r × v_on, logo v_on = V / (q_on + r × q_pn).
    Sem relação confiável (r None) ou com uma só classe, ON = PN = valor médio.
    Unit = n_on × ON + n_pn × PN, vezes o ágio/deságio histórico da unit sobre os componentes.
    """
    if r_pn_on and q_on > 0 and q_pn > 0:
        f_on = (q_on + q_pn) / (q_on + r_pn_on * q_pn)
        f_pn = r_pn_on * f_on
    else:
        f_on = f_pn = 1.0
    if classe == "pn":
        return f_pn
    if classe == "unit":
        return (n_on * f_on + n_pn * f_pn) * (r_unit or 1.0)
    return f_on


def escala_acoes(qtd: int, preco_por_acao_cents: int, pl_cents: Optional[int]) -> int:
    """A CVM recebe a quantidade de ações às vezes em milhares (ex.: Taesa). Se o valor de
    mercado implícito der menos de 2% do patrimônio e ×1000 der algo plausível (5% a 50×),
    a quantidade está em milhares."""
    if not qtd or not preco_por_acao_cents or not pl_cents or pl_cents <= 0:
        return 1
    pvp = qtd * preco_por_acao_cents / pl_cents
    if pvp < 0.02 and 0.05 <= pvp * 1000 <= 50:
        return 1000
    return 1


def classe_fii(imoveis: Optional[int], papel: Optional[int], cotas_fii: Optional[int]) -> str:
    """Tipo do FII pela composição do ativo: > 60% de um grupo define o tipo; senão híbrido."""
    partes = {"tijolo": imoveis or 0, "papel": papel or 0, "fof": cotas_fii or 0}
    total = sum(partes.values())
    if total <= 0:
        return "hibrido"
    tipo, valor = max(partes.items(), key=lambda kv: kv[1])
    return tipo if valor / total > 0.6 else "hibrido"


def ntnb_referencia(curva: Sequence[Tuple[str, float]], dia: str, anos: float = 10.0) -> Optional[float]:
    """Taxa (fração) da NTN-B com vencimento mais próximo de `dia` + `anos` anos.

    curva: [(vencimento ISO, taxa em %)] de uma data-base.
    """
    if not curva:
        return None
    base = date.fromisoformat(dia)
    alvo = base.toordinal() + anos * 365.25
    venc, taxa = min(curva, key=lambda vt: abs(date.fromisoformat(vt[0]).toordinal() - alvo))
    return taxa / 100


# ------------------------------------------------------------- avaliação


def _metodo(nome: str, valor: Optional[float], premissa: str = "", motivo: str = "", na_faixa: bool = True, detalhe=None) -> dict:
    return {
        "nome": nome,
        "valor": valor if valor is not None and valor > 0 else None,
        "premissa": premissa,
        "motivo": "" if valor is not None and valor > 0 else (motivo or "resultado não positivo"),
        "na_faixa": na_faixa,
        "detalhe": detalhe or [],
    }


def _n(x: Optional[float], casas: int = 2) -> str:
    """Número no formato brasileiro (1.234,56)."""
    if x is None:
        return "-"
    return f"{x:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _pct(x: Optional[float]) -> str:
    return "-" if x is None else _n(x * 100, 1) + "%"


def _ntnb_dia(d: dict) -> float:
    """NTN-B de referência do dia. `d["ntnb"]` é a usada no custo de capital (normalizada, se a premissa pedir)."""
    v = d.get("ntnb_dia")
    return d["ntnb"] if v is None else v


def _rotulo_ntnb(d: dict) -> str:
    return "NTN-B" if d.get("ntnb_dia") is None or d["ntnb_dia"] == d["ntnb"] else "NTN-B normalizada"


MIN_HIST = {"acao": 52, "fii": 12}  # semanas (ações) / meses (FII) mínimos para usar o histórico


def avaliar(d: dict, p: Dict[str, float]) -> dict:
    """Roda os métodos aplicáveis sobre os dados coletados `d` com as premissas `p`.

    `d` (ver valuation.py): "tipo" ("acao"|"fii"), "preco" (centavos por título), "ntnb" (fração), e
    os fundamentos do tipo. Valores por título em R$ (float) no resultado.
    """
    if d["tipo"] == "fii":
        metodos = _metodos_fii(d, p)
    else:
        metodos = _metodos_acao(d, p)
    preco = d["preco"] / 100
    margem = p["margem_seguranca"]
    validos = [m for m in metodos if m["na_faixa"] and m["valor"]]
    valores = [m["valor"] for m in validos]
    res: dict = {"metodos": metodos, "preco": preco, "margem": margem, "implicito": retorno_implicito(d, p)}
    if not valores:
        res.update(faixa=None, referencia=None, teto=None, alvo_base=None, alvo_otimista=None, placar={}, gatilhos=[])
        return res
    ref = mediana(valores)
    assert ref is not None
    for m in metodos:
        m["zona"] = zona(preco, m["valor"], margem) if m["valor"] else ""
    placar: Dict[str, int] = {"abaixo do teto": 0, "entre teto e justo": 0, "acima do justo": 0}
    for m in validos:
        placar[m["zona"]] += 1
    otimistas = valores + [v for m in metodos for (rot, v) in m["detalhe"] if rot == "otimista" and v]
    res.update(
        faixa=(min(valores), ref, max(valores)),
        referencia=ref,
        teto=ref * (1 - margem),
        alvo_base=ref,
        alvo_otimista=max(otimistas),
        desconto=preco / ref - 1,
        placar=placar,
    )
    res["gatilhos"] = _gatilhos(d, p, ref)
    return res


def retorno_implicito(d: dict, p: Dict[str, float]) -> Optional[dict]:
    """Diagnóstico do que o preço atual embute (Gordon invertido), comparável ao histórico do próprio ativo.

    - k: retorno real implícito com o D0 e o g das premissas;
    - premio: k − NTN-B do dia (o prêmio que o mercado aceita hoje);
    - premio_premissa / k_premissa: o prêmio e o k usados nos métodos;
    - g_necessario: crescimento perpétuo que justificaria o preço com o k das premissas;
    - hist: prêmio implícito de cada semana do histórico (só ações), a partir de
      d["hist_dy36_ntnb"] = [(DY da média de 36 meses, NTN-B do dia da semana)].
    None sem dividendo/rendimento.
    """
    preco = d["preco"] / 100
    if d["tipo"] == "fii":
        classe = d.get("classe", "hibrido")
        d0, g, premio = d.get("rend_12m"), p.get(f"g_real_fii_{classe}", 0.0), p[f"premio_fii_{classe}"]
        janela = "rendimento 12m"
    else:
        f = _fund_acao(d)
        d0, g, premio = f["dpa36"] or f["dpa12"], p["g_real_acoes"], p["premio_acoes"]
        janela = "média anual 36m" if f["dpa36"] else "12m"
    k = k_implicito(d0, preco, g)
    if k is None:
        return None
    k_prem = d["ntnb"] + premio
    return {
        "d0": d0,
        "janela": janela,
        "g": g,
        "k": k,
        "ntnb_dia": _ntnb_dia(d),
        "premio": k - _ntnb_dia(d),
        "premio_premissa": premio,
        "k_premissa": k_prem,
        "g_necessario": g_implicito(d0, preco, k_prem),
        "hist": [dy * (1 + g) + g - nt for dy, nt in d.get("hist_dy36_ntnb") or [] if dy and dy > 0],
    }


def comparar_ntnb_dia(d: dict, p: Dict[str, float]) -> Optional[dict]:
    """Efeito de usar a NTN-B do dia no lugar da normalizada: métodos que mudam, referência e teto."""
    dia = d.get("ntnb_dia")
    if dia is None or dia == d["ntnb"]:
        return None
    norm = avaliar(deepcopy(d), p)
    d2 = deepcopy(d)
    d2["ntnb"] = dia
    hoje = avaliar(d2, p)
    vd = {m["nome"]: m["valor"] for m in hoje["metodos"]}
    return {
        "ntnb": (d["ntnb"], dia),
        "metodos": [(m["nome"], m["valor"], vd.get(m["nome"])) for m in norm["metodos"] if m["valor"] != vd.get(m["nome"])],
        "referencia": (norm["referencia"], hoje["referencia"]),
        "teto": (norm["teto"], hoje["teto"]),
    }


def _por_titulo(d: dict, valor_total: Optional[float]) -> Optional[float]:
    """Valor da companhia (R$) -> valor por título negociado (ação ou unit)."""
    if valor_total is None or not d.get("acoes"):
        return None
    return valor_total / d["acoes"] * _mult(d)


def _mult(d: dict) -> float:
    """Ações médias por título: ações da unit e ajuste de classe (ver multiplicador_titulo)."""
    return d.get("mult_titulo") or d.get("acoes_por_titulo", 1)


def _fund_acao(d: dict) -> dict:
    """Fundamentos por título (R$) a partir dos totais em centavos."""
    acoes, apt = d.get("acoes") or 0, _mult(d)

    def pt(cents: Optional[int]) -> Optional[float]:
        return None if cents is None or not acoes else cents / 100 / acoes * apt

    div36 = d.get("div_36m")
    return {
        "lpa": pt(d.get("ll_ltm")),
        "vpa": pt(d.get("pl")),
        "dpa12": pt(d.get("div_ltm")),
        "dpa36": None if div36 is None else pt(div36) / 3,  # type: ignore[operator]
    }


def _metodos_acao(d: dict, p: Dict[str, float]) -> List[dict]:
    f = _fund_acao(d)
    k = d["ntnb"] + p["premio_acoes"]
    g = p["g_real_acoes"]
    out: List[dict] = []

    # Bazin: 36m preferido (suaviza pagamento concentrado); 12m como referência
    dpa = f["dpa36"] if f["dpa36"] else f["dpa12"]
    janela = "36m" if f["dpa36"] else "12m"
    out.append(
        _metodo(
            "Bazin",
            bazin(dpa, p["dy_minimo"]),
            f"dividendo médio {janela} R$ {_n(dpa)}/título ÷ DY mínimo {_pct(p['dy_minimo'])}" if dpa else "",
            "sem dividendos pagos no período",
            detalhe=[("só 12m", bazin(f["dpa12"], p["dy_minimo"]))] if janela == "36m" else [],
        )
    )
    out.append(
        _metodo(
            "Graham",
            graham(f["lpa"], f["vpa"]),
            f"raiz(22,5 × LPA {_n(f['lpa'])} × VPA {_n(f['vpa'])})" if f["lpa"] and f["vpa"] else "",
            "LPA ou VPA não positivo",
        )
    )
    out.append(
        _metodo(
            "Gordon",
            gordon(f["dpa36"] or f["dpa12"], k, g),
            f"D0 R$ {_n(f['dpa36'] or f['dpa12'] or 0)} (média anual {janela}), k {_pct(k)} ({_rotulo_ntnb(d)} {_pct(d['ntnb'])} + {_pct(p['premio_acoes'])}), g {_pct(g)}",
            "sem dividendos ou g >= k",
        )
    )
    if d.get("financeira"):
        roe = d["ll_ltm"] / d["pl"] if d.get("ll_ltm") is not None and d.get("pl") else None
        pvpj = pvp_justificado(roe, k, g)
        out.append(
            _metodo(
                "P/VP justificado",
                pvpj * f["vpa"] if pvpj and f["vpa"] else None,
                f"(ROE {_pct(roe)} − g) / (k − g) = {_n(pvpj)}x × VPA {_n(f['vpa'])}" if pvpj and roe and f["vpa"] else "",
                "ROE não positivo ou g >= k",
            )
        )
    else:
        out.append(_dcf_acao(d, p, k))

    hist = d.get("hist") or {}
    ok_hist = len(hist.get("pl", [])) >= MIN_HIST["acao"] or len(hist.get("pvp", [])) >= MIN_HIST["acao"]
    out.append(
        _multiplos(
            "Múltiplos x histórico",
            d,
            f,
            {k2: mediana(v) for k2, v in hist.items() if len(v) >= MIN_HIST["acao"]},
            "mediana de {n} anos".format(n=int(p["janela_anos"])),
            "histórico de preços/fundamentos menor que 1 ano" if not ok_hist else "múltiplos sem base positiva",
        )
    )
    pares = d.get("pares") or {}
    med_pares = {k2: mediana(v) for k2, v in pares.items() if len([x for x in v if x is not None]) >= 2}
    out.append(
        _multiplos(
            "Múltiplos x pares",
            d,
            f,
            med_pares,
            "mediana dos pares " + ", ".join(d.get("pares_tickers") or []),
            "menos de 2 pares com o múltiplo" if d.get("pares_tickers") else "pares não informados (--pares)",
        )
    )
    return out


def _multiplos(nome: str, d: dict, f: dict, mult: Dict[str, Optional[float]], premissa: str, motivo: str) -> dict:
    """Aplica múltiplos de referência (P/L, P/VP, EV/EBITDA) aos fundamentos atuais; valor = mediana deles."""
    det: List[Tuple[str, Optional[float]]] = []
    if mult.get("pl") and f["lpa"] and f["lpa"] > 0:
        det.append((f"P/L {_n(mult['pl'], 1)}x", mult["pl"] * f["lpa"]))
    if mult.get("pvp") and f["vpa"] and f["vpa"] > 0:
        det.append((f"P/VP {_n(mult['pvp'])}x", mult["pvp"] * f["vpa"]))
    if not d.get("financeira") and mult.get("ev_ebitda") and d.get("ebitda_ltm") and d["ebitda_ltm"] > 0:
        eq = mult["ev_ebitda"] * d["ebitda_ltm"] / 100 - (d.get("dl") or 0) / 100
        det.append((f"EV/EBITDA {_n(mult['ev_ebitda'], 1)}x", _por_titulo(d, eq) if eq > 0 else None))
    vals = [v for _, v in det if v and v > 0]
    return _metodo(nome, mediana(vals) if vals else None, premissa, motivo, detalhe=det)


def _dcf_acao(d: dict, p: Dict[str, float], ke: float) -> dict:
    fcf = d.get("fcl_anual")
    if fcf is None or fcf <= 0:
        return _metodo("Fluxo de caixa descontado", None, "", "FCL médio não positivo (FCO + capex da CVM)")
    mc = (d.get("valor_mercado") or 0) / 100
    kd = d["ntnb"] + p["spread_divida"]
    w = wacc(mc, (d.get("divida") or 0) / 100, ke, kd, p["aliquota_ir"])
    anos = int(p["dcf_anos"])
    det = []
    base = None
    for cen in ("pessimista", "base", "otimista"):
        ev = dcf(fcf / 100, anos, p[f"dcf_g_explicito_{cen}"], p[f"dcf_g_perpetuo_{cen}"], w)
        eq = None if ev is None else ev - (d.get("dl") or 0) / 100
        v = _por_titulo(d, eq) if eq and eq > 0 else None
        det.append((cen, v))
        if cen == "base":
            base = v
    prem = (
        f"FCL médio R$ {_n(fcf / 1e8, 0)} mi/ano, WACC {_pct(w)} (ke {_pct(ke)}, kd {_pct(kd)} antes do IR), "
        f"{anos} anos a g {_pct(p['dcf_g_explicito_base'])} + perpetuidade {_pct(p['dcf_g_perpetuo_base'])} (cenário base)"
    )
    return _metodo("Fluxo de caixa descontado", base, prem, "valor da firma menor que a dívida líquida", detalhe=det)


def _metodos_fii(d: dict, p: Dict[str, float]) -> List[dict]:
    rend = d.get("rend_12m")  # R$/cota em 12 meses (float)
    vp = (d.get("vp_cota") or 0) / 100
    classe = d.get("classe", "hibrido")
    premio = p[f"premio_fii_{classe}"]
    k = d["ntnb"] + premio
    g = p.get(f"g_real_fii_{classe}", 0.0)
    out = [
        _metodo(
            "Bazin adaptado",
            bazin(rend, k),
            f"rendimento 12m R$ {_n(rend)} ÷ ({_rotulo_ntnb(d)} {_pct(d['ntnb'])} + prêmio {classe} {_pct(premio)})" if rend else "",
            "sem rendimentos em 12 meses",
        )
    ]
    if g > 0:
        out.append(
            _metodo(
                "Gordon",
                gordon(rend, k, g),
                f"rendimento 12m R$ {_n(rend)}, k {_pct(k)}, g {_pct(g)}" if rend else "",
                "sem rendimentos ou g >= k",
            )
        )
    hist = d.get("hist") or {}
    pvp_h = hist.get("pvp") or []
    med = mediana(pvp_h) if len(pvp_h) >= MIN_HIST["fii"] else None
    out.append(
        _metodo(
            "P/VP x histórico",
            med * vp if med and vp else None,
            f"mediana P/VP {_n(med)}x ({len(pvp_h)} meses) × VP/cota R$ {_n(vp)}" if med else "",
            "histórico menor que 12 meses",
        )
    )
    sp = hist.get("spread") or []
    msp = mediana(sp) if len(sp) >= MIN_HIST["fii"] else None
    den = _ntnb_dia(d) + msp if msp is not None else None
    out.append(
        _metodo(
            "Spread sobre NTN-B x histórico",
            rend / den if rend and den and den > 0 else None,
            f"rendimento 12m ÷ (NTN-B do dia {_pct(_ntnb_dia(d))} + spread mediano {_pct(msp)})" if msp is not None else "",
            "histórico menor que 12 meses" if msp is None else "spread histórico + NTN-B não positivo",
        )
    )
    pares = [x for x in (d.get("pares") or {}).get("pvp", []) if x]
    mp = mediana(pares) if len(pares) >= 2 else None
    out.append(
        _metodo(
            "P/VP x pares",
            mp * vp if mp and vp else None,
            f"mediana P/VP {_n(mp)}x dos pares {', '.join(d.get('pares_tickers') or [])}" if mp else "",
            "menos de 2 pares" if d.get("pares_tickers") else "pares não informados (--pares)",
        )
    )
    return out


def _gatilhos(d: dict, p: Dict[str, float], ref: float) -> List[Tuple[str, float]]:
    """Preços em que vale revisar a posição (alertas, não ordens)."""
    g: List[Tuple[str, float]] = [
        (f"preço {_pct(p['gatilho_acima_justo'])} acima do valor justo de referência", ref * (1 + p["gatilho_acima_justo"]))
    ]
    hist = d.get("hist") or {}
    q = p["percentil_saida"] / 100
    if d["tipo"] == "acao":
        f = _fund_acao(d)
        if f["dpa12"]:
            g.append((f"DY 12m cai abaixo de {_pct(p['dy_minimo_saida'])} (Bazin de saída)", f["dpa12"] / p["dy_minimo_saida"]))
        if len(hist.get("pl", [])) >= MIN_HIST["acao"] and f["lpa"] and f["lpa"] > 0:
            g.append((f"P/L no p{int(p['percentil_saida'])} do histórico", quantil(hist["pl"], q) * f["lpa"]))  # type: ignore[operator]
        if len(hist.get("pvp", [])) >= MIN_HIST["acao"] and f["vpa"] and f["vpa"] > 0:
            g.append((f"P/VP no p{int(p['percentil_saida'])} do histórico", quantil(hist["pvp"], q) * f["vpa"]))  # type: ignore[operator]
    else:
        vp = (d.get("vp_cota") or 0) / 100
        if len(hist.get("pvp", [])) >= MIN_HIST["fii"] and vp:
            g.append((f"P/VP no p{int(p['percentil_saida'])} do histórico", quantil(hist["pvp"], q) * vp))  # type: ignore[operator]
        sp = hist.get("spread") or []
        rend = d.get("rend_12m")
        if len(sp) >= MIN_HIST["fii"] and rend:
            s_lo = quantil(sp, 1 - q)
            den = _ntnb_dia(d) + s_lo  # type: ignore[operator]
            if den > 0:
                g.append((f"spread sobre NTN-B no p{int(round(100 - p['percentil_saida']))} do histórico", rend / den))
    return sorted(g, key=lambda x: x[1])


SENSIBILIDADE = {
    "acao": ["dy_minimo", "premio_acoes", "g_real_acoes", "margem_seguranca"],
    "fii": ["premio_fii_{classe}", "g_real_fii_{classe}", "margem_seguranca"],
}


def sensibilidade(d: dict, p: Dict[str, float], passo: float = 0.01) -> List[dict]:
    """Para cada premissa-chave, ±`passo`: valor de cada método que mudou, referência e teto."""
    base = avaliar(deepcopy(d), p)
    vbase = {m["nome"]: m["valor"] for m in base["metodos"]}
    out = []
    for chave in SENSIBILIDADE[d["tipo"]]:
        chave = chave.format(classe=d.get("classe", "hibrido"))
        if chave not in p:
            continue
        lados = []
        for delta in (-passo, passo):
            p2 = deepcopy(p)
            p2[chave] = max(0.0, p2[chave] + delta)
            lados.append(avaliar(deepcopy(d), p2))
        # por nome: um método pode sumir num dos lados (ex.: Gordon de FII some com g = 0)
        va, vb = ({m["nome"]: m["valor"] for m in lado["metodos"]} for lado in lados)
        nomes = list(dict.fromkeys([*vbase, *va, *vb]))
        metodos = [
            (n, va.get(n), vbase.get(n), vb.get(n))
            for n in nomes
            if not (va.get(n) == vbase.get(n) == vb.get(n))
        ]
        out.append(
            {
                "premissa": chave,
                "metodos": metodos,
                "referencia": (lados[0]["referencia"], base["referencia"], lados[1]["referencia"]),
                "teto": (lados[0]["teto"], base["teto"], lados[1]["teto"]),
            }
        )
    return out
