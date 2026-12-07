# Métodos de valuation

Todos em **termos reais**: k = NTN-B ~10 anos **normalizada** (mediana de
`ntnb_janela_anos`, padrão 5 anos) + prêmio; g real. A NTN-B do dia entra
nos métodos de spread de FII e no retorno implícito (comparam com o mercado
de hoje), e a saída mostra o efeito de trocar a normalizada pela do dia no
custo de capital.
Os métodos calculam o valor da **companhia**, que é convertido em valor por
**título negociado** (ação ON, PN ou unit) pelo ajuste de classes abaixo.
Dados da CVM em base consolidada, **dos controladores** (lucro e PL sem a
parcela dos minoritários).

## Classes de ação (ON, PN, unit)

O mercado precifica as classes de forma diferente e persistente (voto,
prioridade e dividendo maior da PN, liquidez, peso em índice). Ex.: PETR4
negocia em torno de 0,92× a PETR3; BBDC4, em torno de 1,14× a BBDC3. Por
isso o valor da companhia (V) é dividido entre as classes pela **mediana
histórica da relação de preço** r = PN/ON na janela:

- v_ON = V ÷ (ações ON + r × ações PN); v_PN = r × v_ON (a soma das classes
  continua sendo V);
- unit = n_ON × v_ON + n_PN × v_PN, vezes a mediana histórica da relação
  unit ÷ (n_ON × ON + n_PN × PN) (ágio ou deságio da unit sobre os
  componentes; ex.: TAEE11 = 1 ON + 2 PN, relação ≈ 1,00).

Vale para todos os métodos (os de dividendos também: a relação de preço
captura, de forma indireta, a diferença de proventos entre classes).
Exige pelo menos 200 pregões em comum entre as classes na janela; abaixo
disso, ou com uma só classe, o valor por ação é igual para todas e a saída
avisa. A tabela "Relação de preço entre classes" mostra a relação atual e o
percentil dela no histórico: serve para comparar as classes entre si (ex.:
"a PN está com deságio maior que o habitual em relação à ON").

## Ações

| Método | Fórmula | Dados | Fica de fora quando |
| --- | --- | --- | --- |
| **Bazin** | DPA ÷ DY mínimo | DPA = dividendos + JCP pagos (DFC) ÷ ações; média anual de 36 meses (12 meses aparece como detalhe) | sem dividendos pagos |
| **Graham** | √(22,5 × LPA × VPA) | lucro LTM e PL dos controladores ÷ ações | LPA ou VPA ≤ 0 |
| **Gordon** | D0 × (1 + g) ÷ (k − g) | D0 = DPA médio de 36 meses; k = NTN-B + `premio_acoes` | sem dividendos; g ≥ k |
| **P/VP justificado** (só financeiras) | (ROE − g) ÷ (k − g) × VPA | ROE = lucro LTM ÷ PL (controladores) | ROE ≤ 0 |
| **Fluxo de caixa descontado** (não financeiras) | FCF cresce `g explícito` por `dcf_anos`, depois perpetuidade a `g perpétuo`; desconto pelo WACC; − dívida líquida | FCF = FCO + capex (DFC), média de 3 anos; WACC com ke = NTN-B + prêmio, kd = NTN-B + `spread_divida`, IR 34%, pesos = valor de mercado e dívida bruta | FCF médio ≤ 0; valor da firma < dívida líquida |
| **Múltiplos x histórico** | mediana de P/L, P/VP e EV/EBITDA de 5 anos × fundamento atual; valor = mediana dos três | amostra semanal; preço COTAHIST × ações da época ÷ fundamento LTM publicado (≥ 45 dias após o trimestre) | < 1 ano de histórico |
| **Múltiplos x pares** | mediana dos pares × fundamento atual; valor = mediana dos múltiplos | múltiplos atuais dos pares (CVM + último fechamento) | < 2 pares com o múltiplo |

Cada método entra **uma vez** na faixa (Bazin 12m, os cenários do fluxo de
caixa e os múltiplos individuais aparecem como detalhe). Assim nenhuma
família pesa mais só por ter mais variantes.

## FIIs

| Método | Fórmula | Dados | Fica de fora quando |
| --- | --- | --- | --- |
| **Bazin adaptado** | rendimento 12m ÷ (NTN-B + prêmio da classe) | avisos oficiais do FundosNET (reserva: DY mensal × VP/cota da CVM) | sem rendimentos |
| **Gordon** | rendimento 12m × (1 + g) ÷ (k − g) | k = NTN-B + prêmio da classe; g real da classe | g = 0 (papel: seria igual ao Bazin adaptado) |
| **P/VP x histórico** | mediana do P/VP mensal de 5 anos × VP/cota atual | preço do último pregão do mês ÷ VP/cota do informe do mês | < 12 meses |
| **Spread sobre NTN-B x histórico** | rendimento 12m ÷ (NTN-B do dia + spread mediano) | spread mensal = rendimento 12m estimado (CVM) ÷ preço − NTN-B da época | < 12 meses |
| **P/VP x pares** | mediana do P/VP dos pares × VP/cota | último informe + último fechamento de cada par | < 2 pares |

## Resultado

- **Faixa**: mínimo, mediana e máximo dos métodos válidos.
- **Valor justo de referência** = mediana (robusta a um método fora da
  curva). É o **alvo base**.
- **Preço-teto** = referência × (1 − `margem_seguranca`). Cada método também
  mostra o próprio teto.
- **Placar**: cada método válido classifica o preço atual em *abaixo do
  teto*, *entre teto e justo* ou *acima do justo*.
- **Alvo otimista** = maior valor entre os métodos e o cenário otimista do
  fluxo de caixa.
- **Gatilhos de revisão**, em ordem de preço:
  - preço `gatilho_acima_justo` acima da referência;
  - ações: DY 12m abaixo de `dy_minimo_saida` (Bazin de saída), P/L e P/VP no
    percentil `percentil_saida` do histórico;
  - FIIs: P/VP no percentil `percentil_saida`, e spread sobre a NTN-B no
    percentil oposto (p10 = rendimento "caro" em relação ao título público).
- **Sensibilidade**: cada premissa-chave ±1 p.p., mostrando os métodos que
  mudam, a referência e o teto. A referência é mediana: muda pouco quando só
  um método se move, e isso é desejado. Em seguida, o efeito de usar a NTN-B
  do dia no lugar da normalizada (Gordon, DCF e Bazin adaptado).

## Retorno implícito no preço (diagnóstico, fora da faixa)

Gordon invertido: em vez de "quanto vale com o k exigido", "que k o preço
atual entrega". Não é método de valor justo e não entra na faixa nem no
placar.

- **k implícito** = D0 × (1 + g) ÷ P + g, com o mesmo D0 do Gordon (média
  anual de 36 meses nas ações; rendimento 12m nos FIIs) e o g das premissas.
- **Prêmio implícito** = k implícito − NTN-B do dia: o prêmio que o mercado
  aceita hoje. Compare com o prêmio da premissa e, nas ações, com o
  histórico (linha "Prêmio implícito s/ NTN-B" do histórico, semanal: DY da
  média de 36 meses da época × (1 + g) + g − NTN-B da semana). Nos FIIs o
  equivalente histórico é a linha de spread.
- **Crescimento necessário** = (P × k − D0) ÷ (P + D0), com o k das
  premissas: quanto o dividendo teria de crescer, em termos reais e para
  sempre, para o preço atual entregar o retorno exigido.

Leitura: Gordon "acima do justo" com prêmio implícito perto da mediana
histórica significa que a premissa exige mais do que o mercado costuma
exigir do ativo, não que o preço esteja fora do padrão dele. Prêmio
implícito negativo ou crescimento necessário alto mostram que o preço
embute crescimento (ou volta de dividendo) que o Gordon de um estágio não
enxerga.

## Quando cada método serve

| Perfil do ativo | Métodos que fazem sentido | Métodos que distorcem |
| --- | --- | --- |
| Pagadora madura (elétricas, saneamento, bancos grandes) | Bazin, Gordon, P/VP justificado (bancos), múltiplos x histórico | DCF quando o capex de expansão é alto (FCF baixo agora) |
| Crescimento (DY baixo, reinveste) | Múltiplos x histórico e x pares, DCF com cenário otimista | Bazin, Gordon e Graham ficam muito abaixo do preço: medem renda, não crescimento |
| Cíclica (commodities, siderurgia, construção) | Múltiplos x histórico (ciclo inteiro), DCF com FCF médio | Bazin/Graham no pico do ciclo superestimam; no vale, subestimam |
| Holding | P/VP, Bazin | EV/EBITDA e DCF: o EBITDA é basicamente equivalência patrimonial |
| FII de tijolo | todos | P/VP histórico se houve reavaliação grande dos imóveis |
| FII de papel | Bazin adaptado, spread, P/VP | Gordon (g = 0) |

## Limitações conhecidas

- **Preço sem ajuste** (COTAHIST): correto para múltiplos históricos (preço e
  fundamento da mesma época), mas um desdobramento ou grupamento entre o fim
  de um trimestre e o seguinte distorce algumas semanas (a quantidade de ações
  é a do último trimestre). A mediana absorve, e o p10/p90 pode ser afetado.
- **Dividendos = caixa pago (DFC)**, não proventos por data-com; pagamentos
  concentrados ou atrasados distorcem DPA de 12m. Por isso o padrão é 36m.
- **Relação entre classes supõe reversão à média**: mudança estrutural
  (unificação de classes, migração para o Novo Mercado, mudança de estatuto
  sobre dividendos ou tag along) invalida o histórico da relação.
- **Quantidade de ações** vem da composição do capital do ITR/DFP; algumas
  empresas informam em milhares, e algumas trocaram de unidade no meio do
  período (ex.: Bradesco até 2023 em milhares, depois em unidades). O script
  decide em cada data de referência pelo P/VP implícito, converte e avisa na
  base.
- **Spread histórico de FII** usa o rendimento estimado pela CVM (DY mensal
  sobre o PL × VP/cota). Fica próximo do rendimento oficial, mas não é igual.
- **Resultado não recorrente** (venda de ativo, crédito tributário) entra no
  lucro LTM. A análise qualitativa (`analise-fii-acoes`) é que aponta isso.
