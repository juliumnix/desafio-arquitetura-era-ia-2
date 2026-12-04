# INC-04 — Custo com IA triplicou sem erro (cache de prefixo do provider quebrado)

- **Relato original:** `incidents/INC-04-custo-sem-erro.md` (aberto em 2026-09-18, Financeiro, severidade média)
- **ADR da correção:** [ADR-003](../adr/0003-estrutura-do-prompt-para-o-cache-do-provider.md)
- **Itens da suíte:** `inc04-provider-prefix-cache`

## Reprodução

Ambiente limpo, aplicação recebida, pela borda (`localhost:8000`):

```bash
curl -s -X POST localhost:8090/admin/reset
curl -s localhost:8000/ask -H "Authorization: Bearer tok-daniela" \
  -H "Content-Type: application/json" \
  -d '{"question": "Qual a operadora do plano de saúde?"}'
curl -s localhost:8000/ask -H "Authorization: Bearer tok-daniela" \
  -H "Content-Type: application/json" \
  -d '{"question": "As férias coletivas são descontadas do saldo?"}'
curl -s "localhost:8090/admin/calls?last=10"
```

## O que foi observado (aplicação recebida, 2026-12-04)

- As duas perguntas chegam ao modelo (`origin: model` nas duas).
- Em `/admin/calls`, as duas chamadas `answer` têm `cached_tokens: 0`:
  a primeira com `input_tokens: 1643`, a segunda com `input_tokens: 1657`.
  Nenhum token do prefixo foi reaproveitado.
- O volume de perguntas não mudou, mas o custo por dia subiu de US$ 1,59
  (01/08–11/08) para US$ 5,43 (12/08–31/08) — exatamente depois da mudança
  de 12/08 registrada no `app/CHANGELOG.md`.

## Causa

`app/assistant/prompt.py`:

```python
def system_prompt() -> str:
    now = datetime.now(BRT).isoformat()
    return f"Data e hora atual: {now}\n\n{MANUAL}"
```

A data e a hora atuais vão no **início** do prompt do sistema. O cache do
provider é por prefixo: ele só reaproveita a parte inicial idêntica entre
chamadas, com mínimo de 1.024 tokens (`provider-fake/app/main.py`,
`CACHE_MIN_TOKENS = 1024`, `cached_tokens_for`). Como os primeiros tokens
mudam a cada chamada (a data/hora), o prefixo nunca casa e o prompt inteiro
é cobrado a preço cheio — mesmo o `MANUAL` sendo idêntico em todas as
chamadas. A taxa de acerto dos caches de resposta da aplicação não mudou,
porque o problema não está neles: está no prompt enviado ao modelo.

## Correção (resumo; detalhe no ADR-003)

A data e a hora atuais passam para o **fim** do prompt do sistema, depois do
`MANUAL` (que é longo e estável). O modelo continua recebendo data e hora
em toda chamada (a feature de 12/08 continua existindo), mas o prefixo
estável — maior que 1.024 tokens — passa a ser reaproveitado pelo cache do
provider: na segunda chamada seguida, `cached_tokens >= 1024` em
`/admin/calls`.
