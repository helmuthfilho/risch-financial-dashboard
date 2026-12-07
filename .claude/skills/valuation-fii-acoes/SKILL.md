---
name: valuation-fii-acoes
description: Valuation quantitativo de ações e FIIs da B3 — calcula valor justo por vários métodos (Bazin, Graham, Gordon, P/VP justificado, fluxo de caixa descontado, múltiplos x histórico de 5 anos e x pares; para FIIs, Bazin adaptado à NTN-B, Gordon, P/VP histórico, spread sobre a NTN-B e pares), a faixa entre eles, preço-teto com margem de segurança, placar de timing por valuation, preço-alvo, gatilhos de revisão para realização de lucro e sensibilidade às premissas. Use quando o usuário pedir preço-teto, preço justo/valor justo, preço-alvo, "está barato ou caro?", "é bom momento de compra?", "onde realizar lucro?", margem de segurança, Bazin/Graham/Gordon/DCF, ou valuation de um ativo brasileiro (ex.: "qual o preço-teto da TAEE11?", "valuation do HGLG11", "/valuation-fii-acoes PETR4 --premissa dy_minimo=8%"). Para análise qualitativa de relatórios use analise-fii-acoes; as duas se combinam.
model: opus
effort: high
---

Valuation **quantitativo** de ações e FIIs brasileiros. Complementa a skill
`analise-fii-acoes` (qualitativa: os fundamentos estão bons?) respondendo
"quanto vale, segundo cada método, e onde o preço atual está em relação a
isso?".

**Não é recomendação.** Cada número é o resultado de um método com
premissas declaradas. Nunca diga "compre", "venda", "está barato/caro" como
veredito: diga "o preço está X% abaixo do valor justo de referência; 4 de 6
métodos o colocam abaixo do teto". Gatilhos são alertas para o usuário
revisar a posição, não ordens. O app não executa ordens (constituição).

## Setup

Usa a mesma infraestrutura da `analise-fii-acoes`: `BRAPI_TOKEN`/`BRAPI_PLANO`
no `.env` (nunca leia, imprima ou passe o token), scripts dela importados de
`../analise-fii-acoes/scripts/` e o cache dela para CVM/FundosNET/brapi.
Esta skill **depende** daquela: não a remova nem renomeie sem ajustar os
imports (`sys.path` no topo de cada script).

- Só biblioteca padrão (`python3` >= 3.9); não precisa de venv.
- Cache próprio: `.cache/valuation-fii-acoes/` (fora do git; outro local via
  `VALUATION_CACHE_DIR`). Detalhes em `references/fontes-de-dados.md`.
- **Primeira execução**: baixa ~500 MB de COTAHIST da B3 (5 anos, uma vez;
  ~30 s a 2 min) e reduz a ~20 MB; as seguintes usam o cache. Ações sem
  histórico na CVM em cache também baixam ITR/DFP (~30 MB/ano).
- Testes (sem rede), ao alterar os scripts:
  `python3 -m unittest discover -s .claude/skills/valuation-fii-acoes/scripts -p "test_*.py"`
- **Não rode duas execuções em paralelo** (mesmo motivo da outra skill: o
  cache não tem escrita segura entre processos). Um ativo por vez.

## Scripts

Caminho: `.claude/skills/valuation-fii-acoes/scripts/` (abreviado `V/`).
Rode da raiz do repo. Todos têm `--help`.

| Comando | Devolve |
| --- | --- |
| `python3 V/valuation.py TICKER [--pares T1,T2,T3] [--premissa chave=valor ...] [--anos 5] [--tipo acao\|fii] [--classe tijolo\|papel\|fof\|hibrido]` | tudo: base de dados, premissas, tabela de métodos, faixa, teto, placar, histórico em percentis, alvos, gatilhos, sensibilidade, notas |
| `python3 V/historico.py T1 T2 [--anos 5] [--mensal]` | fechamentos diários oficiais da B3 (COTAHIST): resumo, 52 semanas, fechamento anual ou mensal |
| `python3 V/juros.py [--data AAAA-MM-DD] [--janela 5]` | NTN-B de referência (~10 anos), NTN-B normalizada (mediana da janela) e curva; hoje também Selic meta e IPCA esperado 12m (Focus) |

`valuation.py` já chama os outros; `historico.py` e `juros.py` servem para
perguntas pontuais ("qual a NTN-B longa hoje?", "quanto a PETR4 fechou no
fim de cada ano?").

## Fluxo

### 1. Enquadrar

- Ativo e pergunta. Ticker sem pergunta → valuation completo. Pergunta
  pontual ("qual o preço-teto Bazin do X?") → rode o `valuation.py` e
  responda só aquilo, com a premissa usada.
- Ação, unit ou FII: o script detecta (ticker terminado em 11 que esteja no
  FCA da CVM é unit). Força com `--tipo` se errar.
- FII: a classe (tijolo/papel/FoF/híbrido) sai da composição do ativo no
  informe mensal, não do segmento autodeclarado. Se o usuário ou a análise
  qualitativa indicarem outra, use `--classe`.

### 2. Premissas

- Padrão: bloco ```premissas``` de `references/premissas.md` (leia o
  arquivo para explicar o racional quando perguntarem).
- O usuário pediu outro valor **para esta análise** ("com DY mínimo de 8%",
  "margem de 30%") → `--premissa dy_minimo=8% --premissa margem_seguranca=30%`.
  Não edite o arquivo para isso.
- O usuário pediu para **mudar o padrão** ("muda a margem padrão para 25%")
  → edite o bloco em `references/premissas.md` (é versionado: mostre o diff).
- Chaves válidas: as do bloco. Chave errada → o script lista as válidas.

### 3. Pares

Múltiplos x pares só roda com `--pares`. Escolha os pares como na
`analise-fii-acoes` (passo 5 de lá): para empresas, `cvm_cia.py pares` lista
candidatos do mesmo setor da CVM; escolha 2–4 comparáveis de verdade e
**confirme com o usuário** antes de rodar (salvo se ele já disse quais).
Para FIIs, `cvm_fii.py pares` (mesma classe: papel com papel, tijolo com
tijolo do mesmo segmento). Sem pares confirmados, rode sem `--pares` e diga
que o método ficou de fora. Tickers renomeados (ex.: TRPL4 → ISAE4) não são
achados na CVM: o script avisa e segue sem o par.

### 4. Rodar e conferir

`python3 V/valuation.py TICKER --pares ...` (uma execução). Antes de
responder, confira:

- **Base**: lucro, PL, dívida, dividendos e quantidade de ações batem com a
  ordem de grandeza conhecida? Ação com quantidade "em milhares" na CVM sai
  convertida (o script avisa). Valor de mercado absurdo = desconfie da
  quantidade de ações ou do preço de outra classe.
- **Classes**: com ON e PN (ou unit), o valor por título usa a relação
  histórica de preço entre as classes (`references/metodos.md`, "Classes de
  ação"). Se a saída disser "sem ajuste de classe", mencione que ON, PN e
  unit receberam o mesmo valor por ação.
- **Métodos n/a**: cada um traz o motivo. Não preencha com suposição.
- **Dispersão**: faixa muito larga (máx > 3× mín) é informação: os métodos
  discordam porque medem coisas diferentes (ex.: empresa de crescimento com
  DY baixo tem Bazin/Gordon muito abaixo do preço e múltiplos históricos
  perto dele). Explique qual família de métodos faz sentido para o ativo
  (ver `references/metodos.md`, seção "Quando cada método serve").

### 5. Responder

Siga **exatamente** `references/formato-resposta.md` (estrutura fixa, igual
para todos os ativos, para comparar análises entre si e ao longo do tempo).

## Dinheiro (constituição, princípio 1)

Os dados entram em centavos (`int`), como na outra skill. As fórmulas de
valuation usam raiz, potência e desconto, que são operações de ponto
flutuante por natureza: o cálculo intermediário é `float` e o resultado é
**só saída de análise**: nada é persistido nem somado a saldos, e todo valor
monetário exibido é arredondado a centavos. Esse uso está registrado no ADR
0005 (seção "Consequências"). Levar valuation para o app (TypeScript, banco)
é feature nova → fluxo SDD, com dinheiro em centavos.

## Regras

- Dados do usuário (posição, preço médio, quantidade) só se ele fornecer;
  não grave em arquivo versionado. Integração com a carteira do app fica
  para depois da spec de Renda Variável.
- Análise salva só se o usuário pedir, em `.cache/valuation-fii-acoes/analises/`.
- Fonte falhou (B3, Tesouro, BCB, FundosNET, brapi): o script cai para a
  alternativa (COTAHIST de D-1 no lugar da brapi; rendimento estimado pela
  CVM no lugar do FundosNET) e avisa. Diga isso na resposta; não repita em
  loop.
- Esta skill não altera o app (`src/`, banco).
