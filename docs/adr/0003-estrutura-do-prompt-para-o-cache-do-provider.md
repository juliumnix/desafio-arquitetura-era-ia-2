# 0003. Estrutura do prompt para o cache do provider

- Status: aceita
- Data: 2026-12-04
- Nível: software

## Contexto

No **INC-04**, o custo com IA mais que triplicou (de US$ 1,59/dia para
US$ 5,43/dia) sem nenhum erro e sem aumento de volume, a partir de
12/08 — a data da mudança registrada no `app/CHANGELOG.md`, que passou
a colocar a data e a hora atuais no início das instruções do modelo.

O cache do provider é por prefixo: ele reaproveita a parte inicial
idêntica entre chamadas, com mínimo de 1.024 tokens e em blocos de 128
(`provider-fake/app/main.py`, `CACHE_MIN_TOKENS = 1024`,
`CACHE_BLOCK_TOKENS = 128`). Com a data e a hora no início do prompt,
os primeiros tokens mudavam a cada chamada, o prefixo nunca casava e o
prompt inteiro era cobrado a preço cheio — mesmo o manual sendo
idêntico em todas as chamadas. Medido na aplicação recebida: duas
chamadas seguidas ao modelo, `cached_tokens: 0` nas duas, com
`input_tokens` de 1.643 e 1.657.

## Opções consideradas

1. **Tirar a data e a hora do prompt.** Restaura o cache, mas remove a
   feature pedida pelo produto em 12/08 (responder perguntas que
   dependem do dia) — e o enunciado exige que o modelo continue
   recebendo data e hora em toda chamada.
2. **Arredondar a data/hora (só a data, sem hora/minuto).** O prefixo
   casaria dentro do mesmo dia, mas quebraria perguntas que dependem
   da hora e continuaria quebrando o cache na virada do dia; além
   disso, a granularidade da data é decisão de produto, não de custo.
3. **Mover a data e a hora para o fim do prompt do sistema.** O prefixo
   estável (o manual) fica no início e passa a ser cacheado; a data e
   a hora continuam sendo enviadas em toda chamada, só mudam de lugar.

## Decisão

Opção 3 (`app/assistant/prompt.py`, `system_prompt`): o prompt passa a
ser `MANUAL + "\n\nData e hora atual: <iso>"`. Nada muda no conteúdo
enviado ao modelo — só a ordem. O manual tem 5.759 caracteres, então
o prefixo estável fica em ~1.445 tokens pelo critério do provider
(1 token a cada 4 caracteres), bem acima do mínimo de 1.024.

## Consequências

- **Melhora:** na segunda chamada seguida ao modelo, `cached_tokens`
  medido foi 1.408 (blocos de 128), e o custo da chamada caiu de
  US$ 0,0045 para US$ 0,0013 no provider simulado.
- **Piora:** nenhuma conhecida. A data continua no prompt do sistema,
  em toda chamada.
- **A vigiar:** se o manual for encurtado para menos de ~4.096
  caracteres, o prefixo volta a ficar abaixo do mínimo e o cache do
  provider para de ajudar — o item `inc04-provider-prefix-cache` da
  suíte detecta isso.

## Evidência

- INC-04: `docs/incidents/INC-04.md`; item
  `inc04-provider-prefix-cache` (falha na baseline com
  `cached_tokens: 0`, passa na main com `cached_tokens >= 1024`).
  A data e a hora no trace em `development` provam que a feature
  continua existindo (ver ADR-005).
