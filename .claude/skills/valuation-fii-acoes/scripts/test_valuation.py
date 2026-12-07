"""Testes da lógica pura da skill valuation-fii-acoes (sem rede).

Rodar da raiz do repo:
  python3 -m unittest discover -s .claude/skills/valuation-fii-acoes/scripts -p "test_*.py"
"""

from __future__ import annotations

import math
import unittest
from pathlib import Path

from _metodos import (
    acoes_por_titulo,
    amostra_semanal,
    aplicar_overrides,
    avaliar,
    bazin,
    classe_fii,
    comparar_ntnb_dia,
    composicao_unit,
    dcf,
    escala_acoes,
    fechamento_em,
    g_implicito,
    gordon,
    graham,
    k_implicito,
    mediana,
    multiplicador_titulo,
    ntnb_referencia,
    parse_cotahist,
    parse_premissas,
    parse_valor,
    percentil_de,
    pvp_justificado,
    quantil,
    razoes_preco,
    retorno_implicito,
    sensibilidade,
    wacc,
    zona,
)
from juros import ntnb_normalizada, parse_tesouro

PREMISSAS_MD = Path(__file__).resolve().parents[1] / "references" / "premissas.md"


def linha_cotahist(data: str, bdi: str, ticker: str, tpmerc: str, preult: int, fatcot: int = 1) -> bytes:
    """Monta uma linha de 245 posições no layout do COTAHIST."""
    s = (
        "01" + data + bdi + ticker.ljust(12) + tpmerc + "NOME".ljust(12) + "ON".ljust(10) + "   " + "R$  "
        + "0" * 13 * 4 + str(preult).zfill(13) + "0" * 13 * 2 + "0" * 5 + "0" * 18 + "0" * 18 + "0" * 13
        + "0" + "99991231" + str(fatcot).zfill(7) + "0" * 13 + "BRXXXXACNOR0" + "123"
    )
    assert len(s) == 245, len(s)
    return s.encode("latin-1") + b"\r\n"


def premissas():
    return parse_premissas(PREMISSAS_MD.read_text(encoding="utf-8"))


class FormulasTest(unittest.TestCase):
    def test_bazin(self):
        self.assertAlmostEqual(bazin(3.0, 0.06), 50.0)
        self.assertIsNone(bazin(0, 0.06))
        self.assertIsNone(bazin(None, 0.06))

    def test_graham(self):
        self.assertAlmostEqual(graham(2.0, 20.0), math.sqrt(22.5 * 40))
        self.assertIsNone(graham(-1.0, 20.0))
        self.assertIsNone(graham(2.0, 0))

    def test_gordon(self):
        self.assertAlmostEqual(gordon(1.0, 0.10, 0.02), 1.02 / 0.08)
        self.assertIsNone(gordon(1.0, 0.05, 0.05))  # g >= k
        self.assertIsNone(gordon(0.0, 0.10, 0.02))

    def test_gordon_invertido(self):
        # preço = Gordon(k) <=> k_implicito(preço) = k <=> g_implicito(preço, k) = g
        preco = gordon(1.0, 0.10, 0.02)
        self.assertAlmostEqual(k_implicito(1.0, preco, 0.02), 0.10)
        self.assertAlmostEqual(g_implicito(1.0, preco, 0.10), 0.02)
        self.assertIsNone(k_implicito(0, 10.0, 0.01))
        self.assertIsNone(g_implicito(1.0, None, 0.10))

    def test_pvp_justificado(self):
        self.assertAlmostEqual(pvp_justificado(0.20, 0.12, 0.02), 1.8)
        self.assertIsNone(pvp_justificado(-0.05, 0.12, 0.02))

    def test_wacc(self):
        self.assertAlmostEqual(wacc(100, 0, 0.12, 0.09, 0.34), 0.12)
        self.assertAlmostEqual(wacc(50, 50, 0.12, 0.10, 0.34), 0.5 * 0.12 + 0.5 * 0.066)
        self.assertEqual(wacc(0, 10, 0.12, 0.10, 0.34), 0.12)

    def test_dcf_perpetuidade_sem_crescimento(self):
        # FCF constante 10, taxa 10%, g 0: valor = 10 / 0,10 = 100 qualquer que seja o horizonte
        self.assertAlmostEqual(dcf(10, 5, 0.0, 0.0, 0.10), 100.0)

    def test_dcf_com_crescimento(self):
        esperado = sum(10 * 1.02**t / 1.1**t for t in (1, 2)) + 10 * 1.02**2 * 1.01 / (0.1 - 0.01) / 1.1**2
        self.assertAlmostEqual(dcf(10, 2, 0.02, 0.01, 0.10), esperado)

    def test_dcf_invalido(self):
        self.assertIsNone(dcf(-5, 5, 0.02, 0.01, 0.10))
        self.assertIsNone(dcf(10, 5, 0.02, 0.10, 0.10))

    def test_zona(self):
        self.assertEqual(zona(70, 100, 0.2), "abaixo do teto")
        self.assertEqual(zona(80, 100, 0.2), "abaixo do teto")
        self.assertEqual(zona(90, 100, 0.2), "entre teto e justo")
        self.assertEqual(zona(101, 100, 0.2), "acima do justo")


class EstatisticaTest(unittest.TestCase):
    def test_quantil_interpolado(self):
        self.assertEqual(quantil([1, 2, 3, 4, 5], 0.5), 3)
        self.assertAlmostEqual(quantil([1, 2, 3, 4], 0.5), 2.5)
        self.assertAlmostEqual(quantil([10, 20], 0.9), 19)
        self.assertIsNone(quantil([], 0.5))

    def test_mediana_ignora_none(self):
        self.assertEqual(mediana([3, None, 1, 2]), 2)

    def test_percentil(self):
        self.assertEqual(percentil_de(3, [1, 2, 3, 4]), 75.0)
        self.assertEqual(percentil_de(0, [1, 2]), 0.0)


class CotahistTest(unittest.TestCase):
    def test_linha_valida(self):
        self.assertEqual(parse_cotahist(linha_cotahist("20261127", "02", "PETR4", "010", 4214)), (20261127, "PETR4", 4214))

    def test_fii_bdi_12(self):
        self.assertEqual(parse_cotahist(linha_cotahist("20261127", "12", "HGLG11", "010", 14630))[1], "HGLG11")

    def test_descarta_fracionario_opcoes_e_cabecalho(self):
        self.assertIsNone(parse_cotahist(linha_cotahist("20261127", "96", "PETR4F", "020", 4214)))
        self.assertIsNone(parse_cotahist(linha_cotahist("20261127", "02", "PETRL420", "070", 100)))
        self.assertIsNone(parse_cotahist(b"00COTAHIST.2026BOVESPA 20261130" + b" " * 214))

    def test_fator_de_cotacao(self):
        # cotação por lote de 1000: R$ 12,345 por ação -> 1235 centavos (meio para cima)
        self.assertEqual(parse_cotahist(linha_cotahist("20200102", "02", "XPTO3", "010", 1234500, 1000))[2], 1235)

    def test_fechamento_em(self):
        s = [(20260102, 100), (20260105, 110), (20260110, 120)]
        self.assertEqual(fechamento_em(s, 20260105), 110)
        self.assertEqual(fechamento_em(s, 20260107), 110)
        self.assertIsNone(fechamento_em(s, 20260101))
        self.assertEqual(fechamento_em(s, 20991231), 120)

    def test_amostra_semanal(self):
        s = [(20261130, 1), (20261202, 2), (20261204, 3), (20261207, 4)]
        self.assertEqual(amostra_semanal(s), [(20261204, 3), (20261207, 4)])


class ComposicaoTest(unittest.TestCase):
    def test_acoes_por_unit(self):
        self.assertEqual(acoes_por_titulo("1 ON / 2 PN"), 3)
        self.assertEqual(acoes_por_titulo("1 ON e 4 PN"), 5)
        self.assertEqual(acoes_por_titulo(""), 1)

    def test_composicao_unit(self):
        self.assertEqual(composicao_unit("1 ON / 2 PN"), (1, 2))
        self.assertEqual(composicao_unit("1 ON e 4 PN"), (1, 4))
        self.assertEqual(composicao_unit(""), (0, 0))

    def test_razoes_preco_so_dias_em_comum(self):
        pn = [(1, 90), (2, 92), (3, 95)]
        on = [(1, 100), (3, 100)]
        self.assertEqual(razoes_preco(pn, [(on, 1)]), [(1, 0.9), (3, 0.95)])

    def test_razoes_preco_unit(self):
        unit = [(1, 300)]
        on, pn = [(1, 100)], [(1, 101)]
        self.assertAlmostEqual(razoes_preco(unit, [(on, 1), (pn, 2)])[0][1], 300 / 302)

    def test_multiplicador_preserva_valor_da_companhia(self):
        q_on, q_pn, r = 7_442, 5_446, 0.9
        f_on = multiplicador_titulo("on", 0, 0, q_on, q_pn, r, None)
        f_pn = multiplicador_titulo("pn", 0, 0, q_on, q_pn, r, None)
        self.assertAlmostEqual(f_pn / f_on, r)
        # soma das classes = valor da companhia (média por ação × total de ações)
        self.assertAlmostEqual(q_on * f_on + q_pn * f_pn, q_on + q_pn)

    def test_multiplicador_unit(self):
        f_on = multiplicador_titulo("on", 0, 0, 100, 200, 1.1, None)
        f_pn = multiplicador_titulo("pn", 0, 0, 100, 200, 1.1, None)
        self.assertAlmostEqual(multiplicador_titulo("unit", 1, 2, 100, 200, 1.1, 0.98), (f_on + 2 * f_pn) * 0.98)

    def test_multiplicador_sem_relacao_ou_classe_unica(self):
        self.assertEqual(multiplicador_titulo("pn", 0, 0, 100, 200, None, None), 1.0)
        self.assertEqual(multiplicador_titulo("on", 0, 0, 100, 0, 0.9, None), 1.0)
        self.assertEqual(multiplicador_titulo("unit", 1, 2, 100, 200, None, None), 3.0)

    def test_escala_em_milhares(self):
        # Taesa: 1.033.497 "ações" (milhares), R$ 13 por ação, PL R$ 8,2 bi -> P/VP 0,002 sem escala
        self.assertEqual(escala_acoes(1_033_497, 1300, 822_500_000_000), 1000)
        self.assertEqual(escala_acoes(12_888_732_761, 4178, 50_000_000_000_000), 1)
        self.assertEqual(escala_acoes(1000, 1300, None), 1)

    def test_classe_fii(self):
        self.assertEqual(classe_fii(900, 50, 50), "tijolo")
        self.assertEqual(classe_fii(0, 950, 0), "papel")
        self.assertEqual(classe_fii(10, 0, 90), "fof")
        self.assertEqual(classe_fii(500, 500, 0), "hibrido")
        self.assertEqual(classe_fii(None, None, None), "hibrido")

    def test_ntnb_referencia(self):
        curva = [("2030-08-15", 7.4), ("2037-05-15", 7.3), ("2050-08-15", 7.2)]
        self.assertAlmostEqual(ntnb_referencia(curva, "2026-12-04"), 0.073)
        self.assertIsNone(ntnb_referencia([], "2026-12-04"))

    def test_ntnb_normalizada(self):
        curvas = {
            "2020-06-01": [("2030-08-15", 3.0)],  # fora da janela de 5 anos
            "2023-01-02": [("2033-05-15", 6.0)],
            "2024-01-02": [("2035-05-15", 5.0)],
            "2026-12-04": [("2037-05-15", 7.4)],
        }
        m, n = ntnb_normalizada(curvas, "2026-12-04", 5)
        self.assertEqual(n, 3)
        self.assertAlmostEqual(m, 0.06)
        self.assertEqual(ntnb_normalizada(curvas, "2026-12-04", 0), (None, 0))
        self.assertEqual(ntnb_normalizada({}, "2026-12-04", 5), (None, 0))

    def test_parse_tesouro(self):
        csv_txt = (
            "Tipo Titulo;Data Vencimento;Data Base;Taxa Compra Manha;Taxa Venda Manha;PU Compra Manha;PU Venda Manha;PU Base Manha\n"
            "Tesouro IPCA+ com Juros Semestrais;15/05/2035;04/12/2026;7,50;7,62;1;1;1\n"
            "Tesouro IPCA+ com Juros Semestrais;15/08/2060;04/12/2026;;7,41;1;1;1\n"
            "Tesouro IPCA+ com Juros Semestrais;15/08/2026;04/12/2026;0,00;0,00;1;1;1\n"
            "Tesouro Selic;01/03/2031;04/12/2026;0,12;0,13;1;1;1\n"
        )
        self.assertEqual(parse_tesouro(csv_txt), {"2026-12-04": [("2035-05-15", 7.5), ("2060-08-15", 7.41)]})


class PremissasTest(unittest.TestCase):
    def test_arquivo_padrao_tem_todas_as_chaves(self):
        p = premissas()
        for k in ("dy_minimo", "margem_seguranca", "premio_acoes", "premio_fii_tijolo", "dcf_anos", "janela_anos", "ntnb_janela_anos"):
            self.assertIn(k, p)
        self.assertAlmostEqual(p["dy_minimo"], 0.06)
        self.assertEqual(p["dcf_anos"], 5)

    def test_parse_valor(self):
        self.assertAlmostEqual(parse_valor("2,5%"), 0.025)
        self.assertEqual(parse_valor("90"), 90)

    def test_overrides(self):
        p, alt = aplicar_overrides({"dy_minimo": 0.06, "margem_seguranca": 0.2}, ["dy_minimo=8%"])
        self.assertAlmostEqual(p["dy_minimo"], 0.08)
        self.assertEqual(alt, ["dy_minimo"])
        with self.assertRaises(ValueError):
            aplicar_overrides({"dy_minimo": 0.06}, ["inexistente=1"])
        with self.assertRaises(ValueError):
            aplicar_overrides({"dy_minimo": 0.06}, ["dy_minimo"])

    def test_bloco_ausente(self):
        with self.assertRaises(ValueError):
            parse_premissas("sem bloco")


def acao_exemplo(**kw):
    """Empresa fictícia: 100 mi de ações a R$ 20 (centavos nos totais)."""
    d = {
        "tipo": "acao",
        "preco": 2000,
        "ntnb": 0.07,
        "financeira": False,
        "acoes": 100_000_000,
        "acoes_por_titulo": 1,
        "valor_mercado": 2000 * 100_000_000,
        "ll_ltm": 25_000_000_000,  # R$ 250 mi -> LPA 2,50
        "pl": 150_000_000_000,  # R$ 1,5 bi -> VPA 15
        "ebitda_ltm": 50_000_000_000,
        "dl": 20_000_000_000,
        "divida": 40_000_000_000,
        "div_ltm": 15_000_000_000,  # DPA 1,50
        "div_36m": 36_000_000_000,  # média anual DPA 1,20
        "fcl_anual": 20_000_000_000,
        "hist": {"pl": [7.0] * 60 + [9.0] * 60, "pvp": [1.0] * 120, "ev_ebitda": [5.0] * 120},
        "pares": {"pl": [6.0, 10.0], "pvp": [1.2, 1.4], "ev_ebitda": []},
        "pares_tickers": ["AAAA3", "BBBB3"],
    }
    d.update(kw)
    return d


class AvaliarAcaoTest(unittest.TestCase):
    def setUp(self):
        self.p = premissas()

    def test_metodos_e_faixa(self):
        r = avaliar(acao_exemplo(), self.p)
        v = {m["nome"]: m["valor"] for m in r["metodos"]}
        self.assertAlmostEqual(v["Bazin"], 1.20 / 0.06)
        self.assertAlmostEqual(v["Graham"], math.sqrt(22.5 * 2.5 * 15))
        self.assertAlmostEqual(v["Gordon"], 1.20 * 1.01 / (0.12 - 0.01))
        # histórico: P/L mediano 8 × LPA 2,5 = 20; P/VP 1 × 15 = 15; EV/EBITDA 5 × 500 mi − 200 mi = 2,3 bi / 100 mi = 23
        self.assertAlmostEqual(v["Múltiplos x histórico"], 20.0)
        self.assertAlmostEqual(v["Múltiplos x pares"], mediana([8.0 * 2.5, 1.3 * 15]))
        self.assertIsNotNone(v["Fluxo de caixa descontado"])
        valores = [x for x in v.values() if x]
        self.assertAlmostEqual(r["referencia"], mediana(valores))
        self.assertAlmostEqual(r["teto"], r["referencia"] * 0.8)
        self.assertEqual(sum(r["placar"].values()), len(valores))
        self.assertGreaterEqual(r["alvo_otimista"], r["alvo_base"])

    def test_unit_multiplica_por_acoes(self):
        r1 = avaliar(acao_exemplo(), self.p)
        r3 = avaliar(acao_exemplo(acoes_por_titulo=3, preco=6000), self.p)
        self.assertAlmostEqual(r3["referencia"], 3 * r1["referencia"])

    def test_ajuste_de_classe_escala_todos_os_metodos(self):
        r1 = avaliar(acao_exemplo(), self.p)
        r_pn = avaliar(acao_exemplo(mult_titulo=0.95), self.p)
        for a, b in zip(r1["metodos"], r_pn["metodos"]):
            if a["valor"]:
                self.assertAlmostEqual(b["valor"], a["valor"] * 0.95)

    def test_financeira_troca_dcf_por_pvp_justificado(self):
        r = avaliar(acao_exemplo(financeira=True, ebitda_ltm=None, dl=None), self.p)
        nomes = [m["nome"] for m in r["metodos"]]
        self.assertIn("P/VP justificado", nomes)
        self.assertNotIn("Fluxo de caixa descontado", nomes)
        pvpj = next(m for m in r["metodos"] if m["nome"] == "P/VP justificado")
        roe = 250 / 1500
        self.assertAlmostEqual(pvpj["valor"], (roe - 0.01) / (0.12 - 0.01) * 15)

    def test_sem_dividendos_e_prejuizo(self):
        r = avaliar(acao_exemplo(div_ltm=0, div_36m=0, ll_ltm=-1, hist={}, pares={}, pares_tickers=[]), self.p)
        v = {m["nome"]: m for m in r["metodos"]}
        self.assertIsNone(v["Bazin"]["valor"])
        self.assertIsNone(v["Graham"]["valor"])
        self.assertIn("pares não informados", v["Múltiplos x pares"]["motivo"])
        self.assertIsNotNone(r["referencia"])  # DCF ainda vale

    def test_nenhum_metodo(self):
        r = avaliar(
            acao_exemplo(div_ltm=0, div_36m=0, ll_ltm=-1, pl=-1, fcl_anual=-1, ebitda_ltm=-1, hist={}, pares={}), self.p
        )
        self.assertIsNone(r["referencia"])
        self.assertEqual(r["gatilhos"], [])

    def test_gatilhos(self):
        r = avaliar(acao_exemplo(), self.p)
        g = dict(r["gatilhos"])
        self.assertAlmostEqual(g["DY 12m cai abaixo de 4,0% (Bazin de saída)"], 1.5 / 0.04)
        self.assertAlmostEqual(g["P/L no p90 do histórico"], 9.0 * 2.5)
        self.assertEqual([v for _, v in r["gatilhos"]], sorted(v for _, v in r["gatilhos"]))

    def test_retorno_implicito(self):
        # D0 1,20 (média 36m), preço 20, g 1%: k = 1,212/20 + 1% = 7,06%
        r = avaliar(acao_exemplo(ntnb_dia=0.075, hist_dy36_ntnb=[(0.08, 0.05), (0.06, 0.07), (0, 0.06)]), self.p)
        imp = r["implicito"]
        self.assertAlmostEqual(imp["k"], 1.2 * 1.01 / 20 + 0.01)
        self.assertAlmostEqual(imp["premio"], imp["k"] - 0.075)  # contra a NTN-B do dia
        self.assertAlmostEqual(imp["k_premissa"], 0.07 + 0.05)  # premissa usa a NTN-B do custo de capital
        self.assertAlmostEqual(gordon(1.2, imp["k_premissa"], imp["g_necessario"]), 20.0)
        self.assertEqual(len(imp["hist"]), 2)  # DY zero fica de fora
        self.assertAlmostEqual(imp["hist"][0], 0.08 * 1.01 + 0.01 - 0.05)
        self.assertIsNone(retorno_implicito(acao_exemplo(div_ltm=0, div_36m=0), self.p))

    def test_comparar_ntnb_dia(self):
        self.assertIsNone(comparar_ntnb_dia(acao_exemplo(), self.p))
        self.assertIsNone(comparar_ntnb_dia(acao_exemplo(ntnb_dia=0.07), self.p))
        c = comparar_ntnb_dia(acao_exemplo(ntnb=0.06, ntnb_dia=0.075), self.p)
        v = {n: (a, b) for n, a, b in c["metodos"]}
        self.assertEqual(set(v), {"Gordon", "Fluxo de caixa descontado"})  # só os que usam k
        self.assertAlmostEqual(v["Gordon"][0], 1.2 * 1.01 / (0.11 - 0.01))
        self.assertAlmostEqual(v["Gordon"][1], 1.2 * 1.01 / (0.125 - 0.01))
        g = next(m for m in avaliar(acao_exemplo(ntnb=0.06, ntnb_dia=0.075), self.p)["metodos"] if m["nome"] == "Gordon")
        self.assertIn("NTN-B normalizada", g["premissa"])

    def test_sensibilidade(self):
        s = {x["premissa"]: x for x in sensibilidade(acao_exemplo(), self.p)}
        bz = [m for m in s["dy_minimo"]["metodos"] if m[0] == "Bazin"][0]
        self.assertAlmostEqual(bz[1], 1.2 / 0.05)
        self.assertAlmostEqual(bz[3], 1.2 / 0.07)
        self.assertEqual(s["margem_seguranca"]["metodos"], [])


def fii_exemplo(**kw):
    d = {
        "tipo": "fii",
        "classe": "tijolo",
        "preco": 10000,
        "ntnb": 0.07,
        "vp_cota": 11000,
        "rend_12m": 9.6,
        "hist": {"pvp": [0.95] * 30 + [1.05] * 30, "spread": [0.02] * 60},
        "pares": {"pvp": [0.9, 1.0, 1.1]},
        "pares_tickers": ["AAAA11", "BBBB11", "CCCC11"],
    }
    d.update(kw)
    return d


class AvaliarFiiTest(unittest.TestCase):
    def setUp(self):
        self.p = premissas()

    def test_metodos(self):
        r = avaliar(fii_exemplo(), self.p)
        v = {m["nome"]: m["valor"] for m in r["metodos"]}
        k = 0.07 + 0.025
        self.assertAlmostEqual(v["Bazin adaptado"], 9.6 / k)
        self.assertAlmostEqual(v["Gordon"], 9.6 * 1.005 / (k - 0.005))
        self.assertAlmostEqual(v["P/VP x histórico"], 1.0 * 110)
        self.assertAlmostEqual(v["Spread sobre NTN-B x histórico"], 9.6 / 0.09)
        self.assertAlmostEqual(v["P/VP x pares"], 110.0)

    def test_spread_usa_ntnb_do_dia_e_k_a_normalizada(self):
        r = avaliar(fii_exemplo(ntnb=0.06, ntnb_dia=0.07), self.p)
        v = {m["nome"]: m["valor"] for m in r["metodos"]}
        self.assertAlmostEqual(v["Bazin adaptado"], 9.6 / (0.06 + 0.025))
        self.assertAlmostEqual(v["Spread sobre NTN-B x histórico"], 9.6 / 0.09)
        self.assertAlmostEqual(dict(r["gatilhos"])["spread sobre NTN-B no p10 do histórico"], 9.6 / 0.09)
        imp = r["implicito"]
        self.assertAlmostEqual(imp["k"], 9.6 * 1.005 / 100 + 0.005)
        self.assertEqual(imp["hist"], [])

    def test_papel_sem_gordon(self):
        r = avaliar(fii_exemplo(classe="papel"), self.p)
        self.assertNotIn("Gordon", [m["nome"] for m in r["metodos"]])

    def test_historico_curto(self):
        r = avaliar(fii_exemplo(hist={"pvp": [1.0] * 5, "spread": [0.02] * 5}), self.p)
        v = {m["nome"]: m for m in r["metodos"]}
        self.assertIsNone(v["P/VP x histórico"]["valor"])
        self.assertIn("12 meses", v["P/VP x histórico"]["motivo"])

    def test_gatilho_spread(self):
        r = avaliar(fii_exemplo(), self.p)
        g = dict(r["gatilhos"])
        self.assertAlmostEqual(g["spread sobre NTN-B no p10 do histórico"], 9.6 / 0.09)

    def test_sensibilidade_com_metodo_que_some(self):
        # g tijolo 0,5% − 1 p.p. = 0: Gordon some de um dos lados sem quebrar
        s = {x["premissa"]: x for x in sensibilidade(fii_exemplo(), self.p)}
        gordon_linha = [m for m in s["g_real_fii_tijolo"]["metodos"] if m[0] == "Gordon"][0]
        self.assertIsNone(gordon_linha[1])


if __name__ == "__main__":
    unittest.main()
