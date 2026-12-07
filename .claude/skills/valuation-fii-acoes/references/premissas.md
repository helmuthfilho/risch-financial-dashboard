# Premissas padrão

Valores usados por `valuation.py` quando o pedido não diz outra coisa. São
**pontos de partida**, não verdades: ajuste ao seu perfil.

- **Mudar de vez** (todas as análises seguintes): edite o bloco
  ```premissas``` abaixo (formato `chave = valor`; `%` opcional; `#` comenta).
- **Mudar só numa análise**: `--premissa chave=valor` (repetível), ex.:
  `valuation.py TAEE11 --premissa dy_minimo=8% --premissa margem_seguranca=30%`.
  Na saída, as premissas alteradas vêm marcadas com `*`.

Tudo em termos **reais** (acima da inflação): k = NTN-B ~10 anos
normalizada + prêmio; crescimentos (g) são reais. A NTN-B normalizada é a
mediana da NTN-B de referência nos últimos `ntnb_janela_anos`; a do dia
aparece na saída e na comparação "normalizada → do dia".

```premissas
# --- Bazin (ações)
dy_minimo = 6%               # DY exigido para o preço-teto de Bazin
dy_minimo_saida = 4%         # DY abaixo do qual o gatilho "Bazin de saída" dispara

# --- margem e gatilhos
margem_seguranca = 20%       # preço-teto = valor justo de referência × (1 − margem)
gatilho_acima_justo = 10%    # gatilho de revisão: preço X% acima do valor justo de referência
percentil_saida = 90         # gatilho de revisão: múltiplo (ou P/VP de FII) nesse percentil do histórico

# --- custo de capital (prêmio sobre a NTN-B ~10 anos)
ntnb_janela_anos = 5         # NTN-B do custo de capital = mediana dos últimos N anos; 0 = taxa do dia
premio_acoes = 5%
premio_fii_tijolo = 2.5%
premio_fii_papel = 3.5%
premio_fii_hibrido = 3%
premio_fii_fof = 3%

# --- crescimento real na perpetuidade (Gordon, P/VP justificado)
g_real_acoes = 1%
g_real_fii_tijolo = 0.5%     # reajuste real de aluguéis no longo prazo
g_real_fii_papel = 0%        # CRI rende IPCA + taxa: sem crescimento real (Gordon = Bazin adaptado; omitido)
g_real_fii_hibrido = 0.25%
g_real_fii_fof = 0.25%

# --- fluxo de caixa descontado (empresas não financeiras)
dcf_anos = 5
dcf_g_explicito_pessimista = 0%
dcf_g_explicito_base = 2%
dcf_g_explicito_otimista = 4%
dcf_g_perpetuo_pessimista = 0%
dcf_g_perpetuo_base = 1%
dcf_g_perpetuo_otimista = 2%
spread_divida = 2%           # custo real da dívida = NTN-B + spread (antes do IR)
aliquota_ir = 34%            # IR + CSLL, para o benefício fiscal da dívida no WACC

# --- histórico
janela_anos = 5              # anos de histórico para múltiplos, P/VP e spread
```

## Por que estes valores

| Premissa | Racional |
| --- | --- |
| `dy_minimo` 6% | Critério original de Décio Bazin. Com NTN-B acima de 6% reais, é exigente pouco para ações; considere subir quando o juro real estiver alto. |
| `dy_minimo_saida` 4% | Abaixo disso o investidor recebe menos que a inflação + pouco; sinal clássico de "esticado" no critério de Bazin. |
| `margem_seguranca` 20% | Meio-termo entre 15% (ativos previsíveis: elétricas, FIIs de tijolo AAA) e 30% (cíclicas, alavancadas). |
| `ntnb_janela_anos` 5 | O prêmio é somado à NTN-B normalizada (mediana de 5 anos), não à do dia. Gordon, DCF e Bazin adaptado descontam uma perpetuidade: somar um prêmio fixo a um pico de juro real trata o pico como permanente e conta o juro alto duas vezes (o prêmio que o mercado aceita sobre a NTN-B costuma comprimir quando ela dispara). Os métodos de spread de FII continuam com a NTN-B do dia, porque comparam com o mercado de hoje. `0` volta ao comportamento antigo. |
| `premio_acoes` 5 p.p. | Prêmio de risco de ações brasileiras usual em avaliações (4–6 p.p. sobre o juro real longo). |
| `premio_fii_tijolo` 2,5 p.p. | Spread histórico típico do IFIX de tijolo sobre a NTN-B; rendimento isento de IR para PF compensa parte do risco. |
| `premio_fii_papel` 3,5 p.p. | Risco de crédito dos CRIs e ausência de crescimento real. |
| `g_real_acoes` 1% | Perto do crescimento real do PIB per capita; mais que isso exige justificativa setorial. |
| DCF 0/2/4% e 0/1/2% | Cenários simétricos; ajuste por setor (ex.: elétricas reguladas g explícito baixo; tecnologia mais alto). |
| `spread_divida` 2 p.p. | Debêntures de empresas grandes pagam em torno de NTN-B + 1 a 3 p.p. |
| `janela_anos` 5 | Cobre ao menos um ciclo de juros; mais que isso mistura empresas muito diferentes da atual. |
