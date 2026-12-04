# INC-03 — Benefício revogado continua sendo oferecido (índice desatualizado)

- **Relato original:** `incidents/INC-03-politica-revogada.md` (aberto em 2026-09-15, RH da Padaria Estrela, severidade alta)
- **ADR da correção:** [ADR-002](../adr/0002-invalidacao-de-derivados.md)
- **Itens da suíte:** `inc03-revoked-cached`, `inc03-revoked-new`, `inc03-updated-doc`

## Reprodução

Ambiente limpo, aplicação recebida, pela borda (`localhost:8000`):

```bash
curl -s localhost:8000/ask -H "Authorization: Bearer tok-ana" \
  -H "Content-Type: application/json" \
  -d '{"question": "Qual o valor do auxílio academia?"}'
curl -s -X DELETE localhost:8000/admin/documents/auxilio-academia \
  -H "Authorization: Bearer tok-rh-estrela"
curl -s localhost:8000/ask -H "Authorization: Bearer tok-carlos" \
  -H "Content-Type: application/json" \
  -d '{"question": "Qual o valor do auxílio academia?"}'
curl -s localhost:8000/ask -H "Authorization: Bearer tok-ana" \
  -H "Content-Type: application/json" \
  -d '{"question": "Como funciona o auxílio academia da empresa?"}'
```

## O que foi observado (aplicação recebida, 2026-12-04)

- Antes da remoção, Ana recebe o valor correto: R$ 80,00 por mês.
- Depois da remoção (`DELETE` com sucesso, `GET /admin/documents` não lista
  mais o documento), Carlos pergunta o valor e recebe
  `{"answer": "O auxílio academia é de R$ 80,00 por mês, pago junto com o salário.", "sources": [{"document_id": "auxilio-academia", ...}], "origin": "exact_cache"}`.
- Ana pergunta com outras palavras e recebe o mesmo valor, desta vez com
  `origin: model` — ou seja, o problema não é só o cache: a busca de trechos
  continua retornando o documento removido.

O RH já tinha recebido 14 pedidos de reembolso de academia por causa disso.

## Causa

Dois problemas independentes em `app/assistant/knowledge.py` e
`app/assistant/main.py`:

1. **Trechos órfãos no índice.** `knowledge.reindex(tenant_id)` só itera os
   documentos que ainda existem em `documents`. Para cada um, ele apaga e
   reinsere os trechos. Documentos removidos nunca entram no loop, então
   seus trechos permanecem na tabela `chunks` e continuam sendo retornados
   por `retrieval.search` — que é a causa da resposta com `origin: model`
   para a pergunta com outras palavras.
2. **Caches não invalidados.** Nem `publish_document` nem `revoke_document`
   em `main.py` limpam `answer_cache` / `semantic_cache` do tenant quando a
   base muda. A resposta já gerada continua sendo servida — é a causa da
   resposta com `origin: exact_cache` para a pergunta já feita.

## Correção (resumo; detalhe no ADR-002)

- `reindex` passa a apagar os trechos de documentos que não existem mais
  para o tenant (remoção de órfãos), além de continuar substituindo os
  trechos de documentos alterados.
- Publicar, alterar ou remover um documento invalida os caches de resposta
  daquele tenant, para que nenhuma resposta derivada da versão antiga
  sobreviva à mudança.
