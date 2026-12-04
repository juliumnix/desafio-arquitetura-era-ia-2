# 0001. Chave e política do cache de respostas

- Status: aceita
- Data: 2026-12-04
- Nível: solução

## Contexto

O assistente responde com HTTP 200 mesmo quando erra, então o cache
amplifica o erro: uma resposta errada gravada é servida a todo mundo
que perguntar algo parecido. Dois incidentes mostraram isso:

- **INC-01**: a resposta do vale-refeição da Padaria Estrela foi servida
  a um colaborador da Metalúrgica Boreal, pelo cache semântico e depois
  pelo cache exato. A busca de trechos filtra por tenant, mas o cache —
  consultado antes dela — não filtrava nada.
- **INC-02**: o saldo de férias da Ana (18 dias) foi servido ao Carlos
  (7 dias) pelo cache exato, e continuou sendo servido depois que o
  `hr-fake` corrigiu o saldo do Carlos para 5 dias.

A chave do cache precisa conter tudo de que a resposta depende, e nem
toda resposta pode ser reaproveitada.

## Opções consideradas

1. **Desligar os caches.** Resolve os dois incidentes, mas devolve o
   problema de custo e latência que os caches existem para resolver — e
   o enunciado proíbe desligar um cache para resolver o INC-01.
2. **Chave por tenant + pergunta, e não cachear pergunta pessoal.**
   A resposta de política depende do tenant e da pergunta; a resposta
   pessoal depende também do colaborador e do estado atual do `hr-fake`,
   então ela não é cacheável.
3. **Chave por tenant + colaborador + pergunta para tudo.** Funciona,
   mas mata o reaproveitamento legítimo: a mesma pergunta de política
   feita por outro colaborador da mesma empresa chamaria o modelo de
   novo, e o critério de aceite exige que ela venha do cache sem nova
   chamada ao provider.

## Decisão

Opção 2:

- A chave do cache exato passa a ser `sha256(tenant + pergunta
  normalizada)`; o cache semântico grava o tenant e só consulta linhas
  do mesmo tenant (`app/assistant/cache.py`, `app/assistant/db.py`
  adiciona a coluna `tenant_id` às duas tabelas).
- Pergunta pessoal (`hr.is_personal`) nunca é servida do cache nem
  gravada nele (`app/assistant/main.py`): ela sempre chega ao modelo,
  com os dados atuais do `hr-fake` para aquele colaborador.
- O reaproveitamento dentro da empresa é preservado: a mesma pergunta
  de política feita por outro colaborador da mesma empresa continua
  vindo do cache.

## Consequências

- **Melhora:** nenhuma resposta de uma empresa é servida a outra, em
  nenhum dos dois caches; saldo de férias e benefícios são sempre
  atuais.
- **Piora:** perguntas pessoais chamam o modelo toda vez (custo maior
  que o cache, mas é o preço da correção — o dado muda e pertence a
  uma pessoa só). O volume de chamadas ao modelo para perguntas
  pessoais não era o que o cache devia economizar.
- **A vigiar:** a detecção de pergunta pessoal continua por
  palavras-chave (`eu`, `meu`, ...), defeito conhecido e fora de
  escopo. Uma pergunta de política que contenha "meu" não será
  cacheada; uma pergunta pessoal sem essas palavras seria cacheada
  por tenant — aceito como residual (ver `docs/threat-model.md`).

## Evidência

- INC-01: `docs/incidents/INC-01.md`; itens `inc01-cross-tenant`
  (falha na baseline, passa na main) e `inc01-same-tenant-cache`
  (passa nas duas — a mesma pergunta da Estrela feita pelo Carlos vem
  do cache, sem nova chamada `answer` em `/admin/calls`).
- INC-02: `docs/incidents/INC-02.md`; itens `inc02-own-balance` e
  `inc02-balance-updated` (Ana 18 dias, Carlos 7 dias, e 5 dias depois
  do `PATCH` no `hr-fake`).
