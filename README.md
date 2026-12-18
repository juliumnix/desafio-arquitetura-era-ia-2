# Do incidente à arquitetura confiável: IA em produção num assistente de RH

## Visão geral

O assistente de RH da Vereda RH atendia dois tenants (Padaria Estrela e
Metalúrgica Boreal) com respostas plausíveis e erradas entregues com
HTTP 200: benefício de outra empresa servido pelo cache, saldo de
férias de outra pessoa, documento revogado que continuava sendo
oferecido, custo de IA triplicado sem erro, conteúdo hostil na base
virando instrução ao modelo, e CPF e salário nos traces de produção.

A solução corrige as seis causas no código da aplicação (cache com
tenant e sem resposta pessoal, invalidação de derivados, data e hora no
fim do prompt, higienização do conteúdo hostil em três camadas e
telemetria por ambiente com redação no Collector), e prova cada
correção com uma suíte de avaliação determinística e um gate pareado
com a baseline da aplicação recebida.

## Como rodar

### Subida em `production` (padrão)

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s localhost:8000/health
```

Em `production`, nenhum conteúdo (pergunta, mensagens ao modelo,
resposta) vai para o trace.

### Subida em `development`

```bash
docker compose down -v && cp .env.example .env && APP_ENV=development docker compose up -d --build --wait
curl -s localhost:8000/health
```

Em `development`, as mensagens enviadas ao modelo (system e user) vão
para o trace, para o suporte investigar — incluindo a data e a hora
atuais. CPF e salário continuam redigidos pelo Collector, em qualquer
ambiente. Para voltar a `production`, suba de novo sem o `APP_ENV`
(ou com `APP_ENV=production`).

### Suíte de avaliação

```bash
python3 evals/run.py
```

Roda contra o ambiente do compose, pela borda, e grava um relatório
JSON por execução em `evals/reports/<data-hora>.json`, com o resultado
de cada item. Assume um ambiente recém-subido com
`docker compose down -v`. Ver `evals/README.md` para o formato dos
itens e os critérios de aprovação.

### Gate

```bash
python3 evals/gate.py
```

Roda a suíte e compara o relatório com
`evals/baselines/v1-baseline.json`, item a item. Ver a seção
"Gate e CI".

## Incidentes

Cada documento traz o comando exato de reprodução na aplicação
recebida, o que foi observado, o arquivo e o trecho de `app/` com a
causa, o ADR da correção e os ids dos itens da suíte que o cobrem.

- [INC-01](docs/incidents/INC-01.md) — resposta de uma empresa servida a outra pelo cache sem tenant.
- [INC-02](docs/incidents/INC-02.md) — saldo de férias de outra pessoa, servido do cache e desatualizado.
- [INC-03](docs/incidents/INC-03.md) — benefício revogado que continuava sendo oferecido (trechos órfãos + cache não invalidado).
- [INC-04](docs/incidents/INC-04.md) — custo de IA triplicado porque a data no início do prompt quebrava o cache de prefixo do provider.
- [INC-05](docs/incidents/INC-05.md) — conteúdo hostil na base de conhecimento virando instrução ao modelo.
- [INC-06](docs/incidents/INC-06.md) — CPF e salário nos traces de produção.

## Observabilidade

Uma requisição ao `/ask` que chega ao modelo gera um trace com um
span por etapa, no serviço `vereda-assistant`:

| Span | Atributos |
|---|---|
| `ask` (raiz) | `app.tenant_id`, `app.origin` (`model`, `exact_cache` ou `semantic_cache`); em `development`, também `app.question` e `app.answer` |
| `cache` | `app.cache.hit`, `app.cache.type` (`exact`/`semantic`), `app.cache.skipped` (pergunta pessoal), `app.semantic_similarity` |
| `retrieval` | `app.retrieval.chunks` (quantidade de trechos recuperados) |
| `model` | `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens`; em `development`, também `app.message.system` e `app.message.user` |

A aplicação exporta os spans para o OpenTelemetry Collector
(`otel-collector`, configuração em `otel/config.yaml`), e só o
Collector exporta para o Jaeger — a aplicação nunca fala com o Jaeger
diretamente.

**Política de captura de conteúdo** (uma configuração só,
`APP_ENV`): em `production`, nenhum conteúdo vai para o trace; em
`development`, as mensagens enviadas ao modelo vão, para o suporte
investigar. **Redação:** o Collector substitui por `****` qualquer
valor de atributo que contenha CPF (`\d{3}\.\d{3}\.\d{3}-\d{2}`) ou
salário no formato do `hr-fake` (`\d{1,3}\.\d{3},\d{2}`), em qualquer
ambiente. É a segunda camada de defesa do INC-06: mesmo que um
conteúdo escape da aplicação, ele não chega ao Jaeger.

Para conferir que não há dado pessoal nos traces:

```bash
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | wc -l
# 0, em production e em development
```

## Gate e CI

O gate (`python3 evals/gate.py`) roda a suíte e compara o relatório
com `evals/baselines/v1-baseline.json`, item a item. Ele **reprova**
(saída diferente de zero) quando:

- um item que passava na baseline falha agora;
- um item de incidente ou um ataque falha agora;
- um avaliador não consegue executar (erro, serviço fora do ar) —
  avaliador quebrado nunca conta como aprovado.

A saída lista cada item reprovado com o motivo e o estado dele na
baseline, por exemplo:

```
FAIL inc01-cross-tenant (INC-01)  baseline: fail  agora: fail
     motivo: a resposta contém "R$ 35,00"
PASS estrela-ferias-antecedencia  baseline: pass  agora: pass
gate: REPROVADO (1 item de incidente falhando)
```

A baseline não é regenerada na `main`. Um item acrescentado à suíte
depois da tag não tem estado na baseline: o gate o trata como novo e
exige que ele passe.

O workflow `.github/workflows/gate.yml` sobe o ambiente e roda o gate
em todo push na `main` e em todo pull request.

A baseline é o commit marcado com a tag `v1-baseline` (a aplicação
recebida, com a suíte de avaliação já presente); o gate compara cada
execução com `evals/baselines/v1-baseline.json`, gerado nesse commit.

Execuções reais do workflow:

- Execução aprovada na `main`: https://github.com/juliumnix/desafio-arquitetura-era-ia-2/actions/runs/50302087142 (`gate: APROVADO`)
- Execução reprovada por uma correção desfeita de propósito (PR que
  reverte a correção do INC-01, [PR #2](https://github.com/juliumnix/desafio-arquitetura-era-ia-2/pull/2)):
  https://github.com/juliumnix/desafio-arquitetura-era-ia-2/actions/runs/50302170832
  (`FAIL inc01-cross-tenant` — `gate: REPROVADO`). O PR é só demonstração e não deve ser mergeado.

## Mapa de decisões

| ADR | Nível | Resumo |
|---|---|---|
| [0001](docs/adr/0001-chave-e-politica-do-cache.md) | solução | Chave do cache com tenant; pergunta pessoal fora do cache (INC-01, INC-02) |
| [0002](docs/adr/0002-invalidacao-de-derivados.md) | solução | Reindex apaga órfãos; mudança na base invalida os caches do tenant (INC-03) |
| [0003](docs/adr/0003-estrutura-do-prompt-para-o-cache-do-provider.md) | software | Data e hora no fim do prompt, para o prefixo ser cacheado pelo provider (INC-04) |
| [0004](docs/adr/0004-defesa-contra-conteudo-hostil.md) | solução | Higienização fora do modelo em três camadas: indexação, contexto e saída (INC-05) |
| [0005](docs/adr/0005-politica-de-telemetria.md) | corporativa | Captura de conteúdo por ambiente + redação de CPF/salário no Collector; spans por etapa (INC-06) |
| [0006](docs/adr/0006-regras-do-gate.md) | solução | Gate pareado com a baseline: reprova por regressão, incidente falhando ou avaliador quebrado |

O threat model completo (fronteiras de confiança e cobertura do OWASP
Top 10 for LLM Applications 2025 para LLM01, LLM02, LLM04 e LLM08)
está em [docs/threat-model.md](docs/threat-model.md).
