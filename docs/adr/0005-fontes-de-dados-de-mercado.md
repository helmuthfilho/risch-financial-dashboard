---
número: 0005
título: Fontes de dados de mercado (cotações, informes e documentos)
status: aceito
criado_em: 2026-09-27
---

# 0005 — Fontes de dados de mercado (cotações, informes e documentos)

## Status

Aceito (2026-09-27)

## Contexto

A skill `analise-fii-acoes` (apoio à análise de relatórios de FIIs e
empresas da B3) precisa de cotações, proventos, dados fundamentalistas e
relatórios em PDF. A skill `valuation-fii-acoes` (valuation quantitativo:
preço-teto, preço-alvo, múltiplos históricos) reaproveita essas fontes e
precisa também de histórico longo de preços (5 anos ou mais) e de juro real
de referência. As mesmas fontes tendem a ser reutilizadas pelo dashboard
(ex.: preço atual das posições de renda variável), então a escolha
atravessa mais de uma feature.

Forças em jogo: custo (preferência por gratuito), dados oficiais x
agregadores, estabilidade das interfaces, limites de requisição e o
princípio 2 da constituição (dados sensíveis, segredos fora do git).

## Decisão

- **Cotações e valor de mercado: brapi.dev**, autenticada por token em
  `BRAPI_TOKEN` no `.env` (ignorado pelo git; `.env.example` com valor
  vazio), enviado no header `Authorization: Bearer`, nunca na URL nem em
  logs. O plano contratado é declarado em `BRAPI_PLANO` (hoje `gratuito`),
  para o código já respeitar os limites sem sondar a API; cache local das
  respostas.
- **Proventos: fontes oficiais.** FIIs: avisos de rendimentos estruturados
  (XML) do FundosNET. Companhias: dividendos e JCP pagos na DFC da CVM
  (DY aproximado sobre o valor de mercado). A brapi só é usada para
  proventos se `BRAPI_PLANO` indicar um plano pago que os inclua.
- **Dados estruturados: CVM Dados Abertos** (informes mensal/trimestral de
  FII; ITR, DFP, FCA, cadastro e IPE de companhias) — oficial, gratuito, sem
  cadastro.
- **Documentos PDF: FundosNET (B3)** para FIIs e **IPE/RAD (CVM)** para
  companhias. FundosNET não é API oficial: uso com intervalo entre
  requisições, timeout curto e degradação graciosa (a análise segue com os
  dados da CVM se ele falhar).
- **Histórico de preços: séries históricas da B3 (COTAHIST)**: arquivos
  oficiais e gratuitos, sem token, desde 1986, em largura fixa, com
  fechamento em centavos. Anos fechados pelo arquivo anual, meses fechados
  do ano corrente pelo mensal e o mês corrente pelos diários. Cada arquivo é
  baixado uma vez e reduzido aos fechamentos do mercado à vista (ações,
  units, FIIs) num JSON compacto; o ZIP é descartado.
- **Juro real e inflação: Tesouro Transparente e Banco Central.** Taxas
  históricas e atuais da NTN-B (Tesouro IPCA+ com Juros Semestrais) pelo CSV
  de preços e taxas do Tesouro Direto; Selic meta (SGS 432) e IPCA esperado
  (Focus) pelas APIs do BCB. Todos oficiais, gratuitos e sem token.
- Downloads e cache ficam em `.cache/` na raiz, fora do git.

## Alternativas consideradas

- **yfinance** (não oficial, `.SA`): foi a alternativa sob demanda para
  histórico longo até a adoção do COTAHIST, que cobre isso com fonte
  oficial e preço não ajustado (o que os múltiplos históricos precisam).
- **Histórico pela brapi**: limitado a 3 meses no plano gratuito.
- **Curva de juros da ANBIMA** (ETTJ): referência de mercado mais precisa
  que as taxas do Tesouro Direto, mas o histórico completo não é aberto; a
  NTN-B do Tesouro Direto basta para taxa de desconto de valuation.
- **Proventos pela brapi** (plano Startup, pago): daria proventos por
  data-com num só lugar, mas tem custo recorrente; as fontes oficiais
  cobrem o necessário sem custo.
- Alpha Vantage (`.SAO`), HG Brasil Finance, `GOOGLEFINANCE`: cobertura ou
  limites piores para FIIs/proventos brasileiros.
- Scraping de sites de RI: cada empresa tem um formato; custo de manutenção
  alto. Documentos que só existam lá são anexados manualmente pelo usuário.

## Consequências

- Cotação gratuita tem atraso de ~15 min; tempo real oficial da B3 é pago.
- No plano gratuito da brapi (verificado em 27/09/2026) não há proventos,
  o histórico vai até 3 meses com intervalo diário e cada chamada aceita um
  ticker só. Limites e preços mudam: o código tolera recusas (aprende o
  limite pela mensagem de erro e segue com o que o plano permite) e o
  plano deve ser conferido em brapi.dev.
- Proventos de FII vêm do valor oficialmente declarado pelo administrador;
  os de companhias são o caixa pago no período (DFC), não proventos por
  data-com — pagamentos concentrados ou atrasados distorcem o DY.
- Dados da CVM têm defasagem de semanas após o fim de cada período.
- O COTAHIST não ajusta proventos, desdobramentos nem grupamentos. Para
  múltiplos históricos isso é o certo (preço e fundamento da mesma época);
  uma série de retorno ajustado ficaria fora do escopo. O arquivo do ano
  corrente é atualizado diariamente pela B3, com um dia de atraso.
- A primeira carga de 5 anos de COTAHIST baixa ~500 MB uma vez (~20 MB
  depois de reduzido); períodos fechados não expiram.
- Os scripts de valuation fazem cálculo em `float` (raiz, potência,
  desconto) **só para saída de análise**: os dados entram em centavos, nada é
  persistido nem somado a saldos e os valores exibidos são arredondados a
  centavos. Não é exceção ao princípio 1 da constituição, que trata de
  valores armazenados e somados (ver
  [[0003-dinheiro-como-inteiro-em-centavos]]).
- Os scripts atuais vivem nas skills (`.claude/skills/analise-fii-acoes/` e
  `.claude/skills/valuation-fii-acoes/`), em Python, e não escrevem no banco do app. Integrar cotações ao dashboard
  (TypeScript, persistência em centavos conforme
  [[0003-dinheiro-como-inteiro-em-centavos]]) é uma feature nova e passa pelo
  fluxo de spec; este ADR só fixa as fontes.

## Histórico

- 2026-09-27: aceito. No mesmo dia, ajustado com o resultado dos testes
  com o plano gratuito da brapi: proventos passaram a vir de fontes
  oficiais (FundosNET e DFC da CVM) e a premissa de "chamadas agrupadas"
  foi substituída pela declaração do plano em `BRAPI_PLANO`. A escolha das
  fontes (brapi, CVM, FundosNET, IPE) não mudou.
- 2026-12-06: ampliado com o COTAHIST da B3 (histórico de preços) e com
  Tesouro Transparente/BCB (juro real e inflação) para a skill
  `valuation-fii-acoes`. As fontes anteriores não mudaram; yfinance deixou
  de ser a alternativa para histórico longo.
