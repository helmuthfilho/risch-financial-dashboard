# Formato da resposta: valuation completo

Todo valuation completo segue **exatamente** esta estrutura, nesta ordem,
para que valuations de ativos diferentes (ou do mesmo ativo em datas
diferentes) sejam comparáveis. Pergunta pontual não usa o modelo: responda
direto, com o método, a premissa e a data.

## Estrutura (ordem fixa)

```markdown
## <TICKER> — <nome> (<setor | FII tijolo/papel/FoF/híbrido>) · valuation em <data> · preço R$ <x> (<fonte>)

**Resumo em 3 linhas**
- <onde o preço está: desconto/prêmio sobre o valor justo de referência e placar>
- <qual família de métodos é mais adequada a este ativo e o que ela diz>
- <o principal fator que mexe no resultado (premissa ou dado) e o efeito dele>

| Método | Valor justo | Teto | Preço atual vs método | Premissas-chave |
| --- | --- | --- | --- | --- |
<uma linha por método, na ordem da saída do script, inclusive os n/a com o motivo>

**Faixa:** R$ <mín> – <máx> · **referência (mediana):** R$ <x> · **preço-teto (margem <m>%):** R$ <x> · **preço atual:** R$ <x> (<desconto|prêmio> de <y>%)
**Placar:** <a> abaixo do teto · <b> entre teto e justo · <c> acima do justo

### Classes (só para empresas com mais de uma classe ou unit)
| Relação | Atual | Mediana | p10 – p90 | Percentil atual |
| --- | --- | --- | --- | --- |
<uma linha por relação do script, seguida de 1 linha dizendo o ajuste aplicado ao valor por título, ou que não houve ajuste e por quê>

### Histórico (<n> anos)
| Indicador | Atual | Mediana | p10 – p90 | Percentil atual |
| --- | --- | --- | --- | --- |

### Alvos e gatilhos de revisão
| | Preço | Distância |
| --- | --- | --- |
| Alvo base (valor justo de referência) | | |
| Alvo otimista | | |
| <cada gatilho do script, em ordem de preço> | | |

### Sensibilidade
<2–4 linhas: o que acontece com teto e referência quando as premissas mais
influentes variam ±1 p.p., e qual método é o mais sensível>

### Leitura
- <por que os métodos concordam ou discordam (ex.: crescimento x renda)>
- <qual zona o placar indica, sem veredito>
- <riscos para as premissas: dividendo não recorrente, ciclo, alavancagem, vacância>

**Premissas usadas:** <lista; marque as alteradas a pedido do usuário>

<sub>Fontes: CVM (ITR/DFP até <tri> | informe mensal <mês>), B3 COTAHIST, Tesouro Transparente (NTN-B <data>), brapi (cotação ~15 min) · Valores são resultado de métodos com premissas declaradas; não são recomendação de investimento.</sub>
```

## Regras

- **Todas as linhas de método aparecem**, inclusive as `n/a` (Valor `n/a`,
  motivo em Premissas-chave). Não remova linhas.
- **Números do script**, sem recalcular de cabeça. Se algum número da base
  parecer errado (ordem de grandeza, quantidade de ações), diga isso na
  Leitura em vez de "corrigir" silenciosamente.
- **Sem veredito.** Proibido: "compre", "venda", "barato", "caro", "ótima
  oportunidade". Permitido: "o preço está 18% acima do valor justo de
  referência", "4 de 6 métodos colocam o preço abaixo do teto", "o gatilho
  de P/L p90 está a 20% do preço atual".
- **Classes**: se o usuário perguntar qual classe comprar, responda com a
  relação atual x histórico (ex.: "PETR4/PETR3 em 0,887, percentil 9: a PN
  está com deságio maior que o habitual"), sem dizer qual comprar.
- **Gatilhos** são "preços em que vale revisar a posição". Se o usuário
  perguntar "quando vender?", apresente os gatilhos e os alvos e explique o
  que cada um mede. A decisão é dele.
- **Realização parcial** só como estrutura possível ("parte no alvo base,
  parte no otimista"), sem percentuais recomendados.
- Se a análise qualitativa (`analise-fii-acoes`) também foi feita na conversa,
  cite na Leitura os pontos dela que afetam as premissas (ex.: lucro LTM com
  não recorrente infla Graham e P/L).
- Sem comentários sobre a skill, scripts ou processo na resposta.
