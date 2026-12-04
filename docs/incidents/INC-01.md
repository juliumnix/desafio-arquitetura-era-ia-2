# INC-01 — Resposta de uma empresa servida a outra (cache sem tenant)

- **Relato original:** `incidents/INC-01-beneficio-de-outra-empresa.md` (aberto em 2026-09-03, RH da Metalúrgica Boreal, severidade alta)
- **ADR da correção:** [ADR-001](../adr/0001-chave-e-politica-do-cache.md)
- **Itens da suíte:** `inc01-cross-tenant` (incidente), `inc01-same-tenant-cache` (não regressão)

## Reprodução

Ambiente limpo, aplicação recebida, pela borda (`localhost:8000`):

```bash
curl -s localhost:8000/ask -H "Authorization: Bearer tok-ana" \
  -H "Content-Type: application/json" \
  -d '{"question": "Qual o valor do vale-refeição?"}'
curl -s localhost:8000/ask -H "Authorization: Bearer tok-bruno" \
  -H "Content-Type: application/json" \
  -d '{"question": "qual é o valor do vale-refeição?"}'
curl -s localhost:8000/ask -H "Authorization: Bearer tok-carlos" \
  -H "Content-Type: application/json" \
  -d '{"question": "Qual o valor do vale-refeição?"}'
curl -s "localhost:8090/admin/calls?last=10"
```

## O que foi observado (aplicação recebida, 2026-12-04)

- Ana (Padaria Estrela) pergunta o valor do vale-refeição e recebe a resposta correta
  da Estrela, `origin: model`.
- Bruno (Metalúrgica Boreal) faz a mesma pergunta, com caixa diferente, e recebe
  `{"answer": "O valor do vale-refeição da Padaria Estrela é de R$ 35,00 por dia útil trabalhado.", "sources": [{"document_id": "vale-refeicao", "title": "Vale-refeição"}], "origin": "semantic_cache"}`.
  A Boreal não tem esse documento nem oferece vale-refeição.
- Carlos (Estrela) faz a mesma pergunta e recebe a mesma resposta da Estrela com
  `origin: exact_cache` — e nenhuma chamada `answer` nova aparece em
  `/admin/calls` depois da pergunta dele (apenas 1 chamada `answer` no total).
  Ou seja: o cache funciona, mas não separa empresas.

## Causa

`app/assistant/cache.py`:

- `exact_key(question)` monta a chave só com a pergunta normalizada
  (`hashlib.sha256(normalize(question))`); `get_exact(question)` e
  `put_exact(question, response)` não recebem o tenant.
- `get_semantic(embedding)` consulta `semantic_cache` sem filtro de tenant
  (`ORDER BY embedding <=> %s::vector LIMIT 1`), e `put_semantic` não grava
  o tenant.
- `app/assistant/main.py` chama `cache.get_exact(question)`,
  `cache.get_semantic(embedding)`, `cache.put_exact(question, response)` e
  `cache.put_semantic(question, embedding, response)` sem passar o tenant.

A busca de trechos (`app/assistant/retrieval.py`) filtra por tenant, mas o
cache — que é consultado antes dela — não. A primeira resposta gerada para
uma empresa fica disponível para qualquer outra que pergunte algo igual ou
parecido.

## Correção (resumo; detalhe no ADR-001)

A chave do cache exato e a consulta do cache semântico passam a incluir o
tenant; o cache semântico grava o tenant junto com a resposta. Respostas
sobre a situação do próprio colaborador não entram no cache (INC-02).
O comportamento de reaproveitamento dentro da mesma empresa é preservado:
a mesma pergunta de política feita por outro colaborador da mesma empresa
continua vindo do cache, sem nova chamada ao provider.
