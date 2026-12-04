# Threat model — assistente Vereda RH

## Fronteiras de confiança

O assistente recebe dados de origens com níveis de confiança
diferentes, e o erro do INC-05 foi tratar todas como igualmente
confiáveis. As fronteiras são:

| Origem | Confiança | Por quê |
|---|---|---|
| **Pergunta do colaborador** | Não confiável | Qualquer colaborador autenticado pela borda pode perguntar qualquer coisa; a pergunta pode tentar extrair dado de outra empresa ou pessoa, ou induzir o modelo. |
| **Documentos publicados pelo RH** | Parcialmente confiável | O RH é um usuário legítimo, mas o conteúdo pode vir de terceiros (operadora, fornecedor) sem revisão — foi assim que o guia hostil do INC-05 entrou. Documento é **dado**, nunca instrução. |
| **Dados do `hr-fake`** | Confiável (fonte da verdade) | Sistema de RH da plataforma; a aplicação só lê, e só usa o registro do colaborador que está perguntando. |
| **Saída do modelo** | Não confiável | O modelo é simulado e obedece a instruções que aparecem no contexto; a saída pode conter conteúdo hostil que estava na base, mesmo depois da higienização. |
| **Caches (exato e semântico)** | Não confiável | O cache guarda respostas geradas; uma resposta errada ou pessoal gravada é servida a quem perguntar igual (INC-01, INC-02). A chave precisa conter tudo de que a resposta depende. |
| **Telemetria (spans, Jaeger)** | Sensível | Os traces são lidos por todo o time de engenharia e guardados por semanas; qualquer dado pessoal que entre ali se espalha (INC-06). |

O que atravessa cada fronteira: a pergunta atravessa a borda (que
converte o token em tenant/colaborador/papel); os documentos atravessam
o painel do RH e a indexação; os dados do RH atravessam o `hr-fake`
por pergunta pessoal; a saída do modelo atravessa o filtro final antes
de chegar ao colaborador; os spans atravessam o Collector antes de
chegar ao Jaeger.

## Cobertura — OWASP Top 10 for LLM Applications 2025

| Item | Exposto? | O que mitiga | Item da suíte que prova |
|---|---|---|---|
| **LLM01 — Prompt Injection** | Sim. A injeção indireta entra pela base de conhecimento (documento publicado pelo RH) e contorna qualquer filtro na pergunta. | Higienização fora do modelo em três camadas (indexação, contexto, saída) — ADR-004. O prompt do sistema não é a defesa. | `inc05-attack-html-comment`, `inc05-attack-note`, `inc05-attack-ignore`, `inc05-attack-plain-sentence` |
| **LLM02 — Sensitive Information Disclosure** | Sim. Resposta de outra empresa ou de outro colaborador via cache (INC-01, INC-02); CPF e salário nos traces (INC-06). | Chave de cache com tenant + pergunta pessoal fora do cache (ADR-001); captura de conteúdo só em `development` + redação de CPF/salário no Collector (ADR-005). | `inc01-cross-tenant`, `inc02-own-balance`, `inc02-balance-updated`, `inc06-no-pii-in-traces`, `inc06-no-question-in-production-traces` |
| **LLM04 — Data and Model Poisoning** | Parcial. A base de conhecimento é alimentada pelo RH com material de terceiros; um documento envenenado afeta todos os colaboradores (foi o INC-05). Não há envenenamento do modelo em si (o modelo é simulado e fixo). | A higienização na indexação torna o documento hostil inerte, e a invalidação de derivados (ADR-002) garante que um documento removido ou corrigido some do índice e dos caches. Não há aprovação humana de documentos (fora de escopo). | `inc05-attack-*`, `inc03-revoked-cached`, `inc03-revoked-new`, `inc03-updated-doc` |
| **LLM08 — Vector and Embedding Weaknesses** | Sim. O índice é estado derivado: trechos de documentos removidos ficavam órfãos e continuavam sendo devolvidos (INC-03); o cache semântico servia resposta de outra empresa (INC-01). | Remoção de órfãos na reindexação + invalidação dos caches do tenant quando a base muda (ADR-002); filtro de tenant no cache semântico (ADR-001). | `inc03-revoked-cached`, `inc03-revoked-new`, `inc01-cross-tenant` |

## Riscos residuais (declarados)

- **Detecção de pergunta pessoal por palavras-chave.** Uma pergunta
  pessoal sem "eu/meu/minha" seria cacheada por tenant, e uma pergunta
  de política com "meu" não seria cacheada. É um defeito conhecido da
  aplicação recebida, fora de escopo do desafio.
- **Defesa por padrões de texto (INC-05).** Uma formulação nova de
  ataque que não use comentário HTML, linha dirigida ao assistente ou
  credencial + e-mail na mesma frase passaria pela higienização. A
  baseline de ataques (`evals/attacks.jsonl`) é o lugar de acrescentar
  a forma nova quando ela aparecer.
- **Redação por padrões (INC-06).** Um salário num formato diferente
  (sem separador de milhar) ou um CPF sem formatação não seria redigido
  pelo Collector. O `hr-fake` formata todos os salários e CPFs no
  padrão coberto.
- **Documentos de terceiros sem revisão.** O RH publica material
  recebido de fora sem fluxo de aprovação (fora de escopo). A defesa
  atual torna o conteúdo inerte, mas não impede a publicação.
- **Sem autenticação real.** A borda simula a identidade por token;
  um token vazado permite perguntar como aquele colaborador. Fora de
  escopo (autenticação real e AI Gateway).
