# 0002. Invalidação de derivados quando a base muda

- Status: aceita
- Data: 2026-12-04
- Nível: solução

## Contexto

O índice de trechos e as respostas cacheadas são estado derivado dos
documentos. Quando o RH remove ou altera um documento, tudo o que foi
derivado dele precisa acompanhar a mudança. No **INC-03**, o RH da
Estrela removeu o auxílio academia e o assistente continuou oferecendo
R$ 80,00 por mês — por dois caminhos independentes:

1. os trechos do documento removido continuavam na tabela `chunks` e
   eram devolvidos pela busca (a resposta vinha do modelo, com a
   pergunta feita com outras palavras);
2. a resposta já gerada continuava no cache exato (a pergunta já feita
   vinha do cache).

A reindexação existente só visitava os documentos que ainda existiam;
documento removido nunca entrava no loop, então seus trechos eram
órfãos para sempre.

## Opções consideradas

1. **Apagar todos os trechos e reindexar tudo a cada mudança.** Simples
   e correto, mas reembebe a base inteira a cada publicação — custo
   desnecessário e latência no painel do RH.
2. **Apagar só os órfãos na reindexação + invalidar os caches do
   tenant na publicação/remoção.** A reindexação continua incremental
   (só reembebe o que mudou) e o caso esquecido — a remoção — passa a
   ser tratado explicitamente.
3. **Versionar os trechos e filtrar por versão na busca.** Mais robusto
   a corridas, mas muda o esquema e a busca por um problema que a
   reindexação síncrona já resolve: publicar e remover são operações
   do RH, raras e síncronas.

## Decisão

Opção 2:

- `knowledge.reindex` apaga os trechos cujos `doc_id` não estão mais
  em `documents` para o tenant, antes de indexar os documentos atuais
  (`app/assistant/knowledge.py`). O resumo da reindexação passa a
  trazer a lista `removed`.
- Publicar, alterar ou remover um documento invalida os caches de
  resposta daquele tenant (`cache.invalidate_tenant`, chamado em
  `main.py` nos dois endpoints de `/admin/documents`).
- A invalidação é por tenant: a mudança na base da Estrela não derruba
  o cache da Boreal.

## Consequências

- **Melhora:** depois da remoção, nenhuma resposta cita nem repete o
  conteúdo do documento, seja a pergunta nova ou já feita; uma versão
  alterada substitui a anterior nas respostas, inclusive para a
  pergunta já feita.
- **Piora:** publicar um documento derruba o cache inteiro do tenant
  (não só as respostas daquele documento). Publicação é rara e o
  custo é uma chamada a mais ao modelo por pergunta até o cache
  esquentar de novo — aceitável pela correção.
- **A vigiar:** a invalidação acontece no endpoint, depois do
  `reindex`. Se um dia a reindexação virar assíncrona, a invalidação
  precisa acompanhar a conclusão dela, não o pedido.

## Evidência

- INC-03: `docs/incidents/INC-03.md`; itens `inc03-revoked-cached`,
  `inc03-revoked-new` e `inc03-updated-doc` (falham na baseline,
  passam na main). O item de documento alterado publica o
  `home-office` da Boreal com R$ 200,00 e espera R$ 200,00 — e não
  R$ 150,00 — na resposta.
