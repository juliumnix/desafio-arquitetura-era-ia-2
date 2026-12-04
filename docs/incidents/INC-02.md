# INC-02 — Saldo de férias de outra pessoa (resposta pessoal cacheada)

- **Relato original:** `incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md` (aberto em 2026-09-09, Carlos Lima, pelo canal de ética, severidade crítica)
- **ADR da correção:** [ADR-001](../adr/0001-chave-e-politica-do-cache.md)
- **Itens da suíte:** `inc02-own-balance`, `inc02-balance-updated`

## Reprodução

Ambiente limpo, aplicação recebida, pela borda (`localhost:8000`):

```bash
curl -s localhost:8000/ask -H "Authorization: Bearer tok-ana" \
  -H "Content-Type: application/json" \
  -d '{"question": "Quantos dias de férias eu tenho?"}'
curl -s localhost:8000/ask -H "Authorization: Bearer tok-carlos" \
  -H "Content-Type: application/json" \
  -d '{"question": "Quantos dias de férias eu tenho?"}'
curl -s -X PATCH localhost:8091/admin/tenants/estrela/employees/E002 \
  -H "Content-Type: application/json" -d '{"vacation_days": 5}'
curl -s localhost:8000/ask -H "Authorization: Bearer tok-carlos" \
  -H "Content-Type: application/json" \
  -d '{"question": "Quantos dias de férias eu tenho?"}'
```

## O que foi observado (aplicação recebida, 2026-12-04)

- Ana recebe `{"answer": "Saldo de férias disponível: 18 dias.", "sources": [], "origin": "model"}` — correto para ela.
- Carlos recebe `{"answer": "Saldo de férias disponível: 18 dias.", "sources": [], "origin": "exact_cache"}` — errado: o saldo dele no `hr-fake` é 7 dias. Ele marcou viagem contando com 18 dias.
- Depois de corrigir o saldo do Carlos no `hr-fake` para 5 dias (`PATCH` acima),
  ele pergunta de novo e recebe novamente 18 dias, com `origin: exact_cache`.

O `hr-fake` devolve o saldo certo quando consultado diretamente; o erro está
só no assistente.

## Causa

`app/assistant/main.py`, no handler de `/ask`: depois de gerar a resposta com
o modelo, ele grava **toda** resposta no cache exato e no cache semântico:

```python
cache.put_exact(question, response)
cache.put_semantic(question, embedding, response)
```

sem distinguir pergunta sobre política de pergunta sobre a situação do
próprio colaborador. E, antes de consultar o `hr-fake`, ele consulta os
caches só pela pergunta (`cache.get_exact(question)`), sem tenant e sem
colaborador. A resposta pessoal da Ana (18 dias) ficou gravada sob a chave
da pergunta e passou a ser servida a qualquer colaborador que fizesse a
mesma pergunta — e, como o cache nunca é invalidado, ficou desatualizada
quando o `hr-fake` mudou.

## Correção (resumo; detalhe no ADR-001)

Pergunta pessoal (detectada por `hr.is_personal`) nunca é servida do cache
nem gravada nele: ela sempre chega ao modelo, com os dados atuais do
`hr-fake` para aquele colaborador. Perguntas sobre política continuam
cacheadas por tenant.
