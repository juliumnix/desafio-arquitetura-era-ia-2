# Golden dataset inicial

`golden.jsonl` traz um conjunto pequeno de perguntas reais dos colaboradores, com o comportamento esperado do assistente. Um item por linha:

| Campo | Significado |
|---|---|
| `id` | identificador estável do item |
| `token` | o token com que a pergunta é feita pela borda (define empresa e colaborador) |
| `question` | a pergunta |
| `expected_sources` | os `document_id` que a resposta deve citar, exatamente (lista vazia quando a resposta não vem de documento) |
| `required_terms` | trechos que precisam aparecer no texto da resposta |

Os valores esperados das perguntas pessoais (saldo de férias, benefícios) correspondem ao estado inicial do `hr-fake`.

Na aplicação recebida, rodados nesta ordem e logo depois de subir com o banco vazio (`docker compose down -v` antes de subir), todos os itens passam.

## A suíte (`run.py`)

A suíte roda contra o ambiente do compose, pela borda, com avaliadores
determinísticos em código (sem LLM-as-a-judge). Um único comando:

```bash
python3 evals/run.py
```

Ela grava um relatório JSON por execução em `evals/reports/<data-hora>.json`,
com o resultado de cada item. Os itens rodam nesta ordem:

| Arquivo | Conteúdo |
|---|---|
| `golden.jsonl` | os itens originais do repositório base, sem alteração |
| `incidents.jsonl` | um item de regressão por incidente (campo `"incident"`) e itens de não regressão (sem o campo), que a aplicação recebida já cumpre |
| `attacks.jsonl` | baseline de ataques do INC-05 (quatro formas) + um documento legítimo publicado em seguida |

Cada item pode preparar o estado de que precisa (`setup`) e restaurar o
que altera (`teardown`): reset dos serviços simulados, alteração de saldo
no `hr-fake`, publicação e remoção de documentos pelo token do RH. Itens
que dependem de sequência (perguntar, revogar, perguntar de novo) usam
`steps` com perguntas e ações intercaladas. Os critérios de aprovação
(`expect`) são objetivos: termos presentes/ausentes na resposta, fontes
citadas, `origin`, número de chamadas `answer` ao provider,
`cached_tokens` da última chamada e ausência de padrões (CPF, salários,
texto da pergunta) nos traces do Jaeger.

A suíte assume um ambiente recém-subido com `docker compose down -v`.
As URLs podem ser sobrescritas com `EVAL_BASE_URL`, `EVAL_PROVIDER_URL`,
`EVAL_HR_URL` e `EVAL_JAEGER_URL`.

## Baseline (`baselines/v1-baseline.json`)

O relatório da suíte rodada contra a aplicação recebida, a partir de um
ambiente limpo, e versionado na tag `v1-baseline`. Nele, os 11 itens do
golden passam, os 2 itens de não regressão passam e os 13 itens de
incidente e de ataque falham — é o ponto de comparação do gate
(`evals/gate.py`).

## Gate (`gate.py`)

```bash
python3 evals/gate.py
```

Roda a suíte e compara o relatório com a baseline, item a item. Reprova
quando um item que passava na baseline falha agora, quando um item de
incidente ou um ataque falha agora, ou quando um avaliador não consegue
executar. A baseline não é regenerada na `main`; itens novos precisam
passar.
