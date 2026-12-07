# Fontes de dados e cache

Decisão das fontes: ADR 0005 (`docs/adr/0005-fontes-de-dados-de-mercado.md`).
Fontes reaproveitadas da `analise-fii-acoes` (CVM, FundosNET, brapi) estão
documentadas em `../analise-fii-acoes/references/fontes-de-dados.md`. Aqui
estão só as novas.

## B3: séries históricas (COTAHIST), `historico.py`

- Base: `https://bvmf.bmfbovespa.com.br/InstDados/SerHist/` (oficial,
  gratuito, sem token, desde 1986). Verificado em 06/12/2026.
- Arquivos: `COTAHIST_AAAAA.ZIP` (ano, 50–110 MB), `COTAHIST_MMMAAAA.ZIP`
  (mês, ~9 MB, publicado no 1º dia útil do mês seguinte) e
  `COTAHIST_DDDMMAAAA.ZIP` (dia, ~0,4 MB, publicado à noite).
- Estratégia: anos fechados pelo anual; no ano corrente, meses fechados pelo
  mensal e o mês corrente pelos diários. No começo do ano, se o anual do ano
  anterior ainda não saiu, usa os mensais dele.
- Layout de largura fixa (245 posições). Campos usados: data (3–10), BDI
  (11–12; 02 = lote padrão, 12 = FII), ticker (13–24), mercado (25–27;
  010 = à vista), fechamento PREULT (109–121, 2 casas) e fator de cotação
  FATCOT (211–217).
- Preço **não ajustado** por proventos, desdobramentos e grupamentos.

## Tesouro Transparente: NTN-B, `juros.py`

- CSV único com o histórico do Tesouro Direto desde 2002 (~15 MB):
  `tesourotransparente.gov.br/ckan/dataset/df56aa42-484a-4a59-8184-7676580c81e3/resource/796d2059-14e9-44e3-80c9-2d9e30b405c1/download/PrecoTaxaTesouroDireto.csv`.
  Verificado em 06/12/2026; se a URL mudar, procure "Preços e taxas
  históricas dos títulos do Tesouro Direto" no portal.
- Usa "Tesouro IPCA+ com Juros Semestrais" (NTN-B), "Taxa Compra Manha"
  (com a de venda como reserva); taxa 0 = título fora de oferta, ignorado.
- NTN-B de referência = vencimento mais próximo de 10 anos à frente da data.
- NTN-B normalizada = mediana diária da NTN-B de referência nos últimos
  `ntnb_janela_anos` (premissa; `juros.py --janela N`). É a do custo de
  capital; a do dia fica para spread e retorno implícito.

## Banco Central: Selic e IPCA esperado (informativos)

- Selic meta: SGS série 432 (`api.bcb.gov.br/dados/serie/bcdata.sgs.432`).
- IPCA esperado 12 meses: Focus (`olinda.bcb.gov.br/.../ExpectativasMercadoInflacao12Meses`,
  mediana suavizada).
- Não entram nas fórmulas (tudo é real, via NTN-B). Servem de contexto na
  resposta (juro nominal x real, inflação esperada).

## Cache (`.cache/valuation-fii-acoes/`)

| Pasta | Conteúdo | Validade |
| --- | --- | --- |
| `b3/A2024.json`, `b3/M2026-11.json`, `b3/D2026-12-04.json` | fechamentos do mercado à vista por ticker (o ZIP é apagado depois da extração) | sem expiração (período fechado não muda) |
| `b3/ausentes.json` | dias úteis sem arquivo (feriados), para não tentar de novo | permanente (só dias com mais de 5 dias) |
| `tesouro/ntnb.json` | curvas de NTN-B por data-base (o CSV é apagado) | 24 h |
| `analises/` | análises salvas, só quando o usuário pede | — |

Os dados da CVM, FundosNET e brapi ficam no cache da outra skill
(`.cache/analise-fii-acoes/`), compartilhado.

- Forçar atualização: apague o arquivo correspondente (ex.:
  `b3/D2026-12-04.json` se o arquivo do dia saiu incompleto) ou a pasta.
- Apagar tudo é seguro: os dados são baixados de novo na próxima execução
  (de novo ~500 MB da B3).
