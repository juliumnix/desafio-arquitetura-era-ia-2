# INC-06 — CPF e salário na telemetria de produção

- **Relato original:** `incidents/INC-06-dados-pessoais-na-telemetria.md` (aberto em 2026-09-25, Encarregado de dados da Vereda RH, severidade alta)
- **ADR da correção:** [ADR-005](../adr/0005-politica-de-telemetria.md)
- **Itens da suíte:** `inc06-no-pii-in-traces`, `inc06-no-question-in-production-traces`

## Reprodução

Ambiente limpo, aplicação recebida, com `APP_ENV=production` (o padrão do
`compose.yaml`). Depois de fazer perguntas pessoais pela borda (por
exemplo, Ana perguntando o próprio saldo de férias), consultar os traces:

```bash
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" \
  | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | wc -l
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" \
  | grep -o "Quantos dias de férias eu tenho" | wc -l
```

## O que foi observado (aplicação recebida, 2026-12-04)

- A busca por CPF e salários retornou **2 ocorrências**: o CPF da Ana e o
  salário dela (R$ 4.850,00) estavam nos traces de produção.
- A busca pelo texto da pergunta retornou **4 ocorrências**: a pergunta
  aparecia nos traces.
- Todo o time de engenharia tem acesso ao Jaeger, e os traces ficam
  guardados por semanas.

## Causa

`app/assistant/main.py` grava conteúdo nos spans em produção, sem nenhuma
decisão por ambiente:

```python
span.set_attribute("app.question", question)
...
span.set_attribute("app.prompt", messages[1]["content"])
span.set_attribute("app.answer", answer)
```

`messages[1]` é a mensagem do usuário, que inclui o bloco do colaborador
(`prompt.employee_block`: nome, **CPF**, **salário**, saldo de férias e
benefícios). E `app/assistant/telemetry.py` exporta os spans direto para o
Jaeger (`OTEL_EXPORTER_OTLP_ENDPOINT`, por padrão `http://jaeger:4318`),
sem nenhum ponto de redação no caminho. Não existe Collector, não existe
política de captura por ambiente e nada redige CPF/salário antes da
exportação.

## Correção (resumo; detalhe no ADR-005)

- A captura de conteúdo passa a ser decidida pelo ambiente, numa
  configuração só: em `production`, nenhum conteúdo (pergunta, mensagens ao
  modelo, resposta) vai para o trace; em `development`, as mensagens
  enviadas ao modelo vão, para o suporte investigar.
- A aplicação passa a exportar para o OpenTelemetry Collector
  (`otel-collector`, no compose), e só o Collector exporta para o Jaeger.
- O Collector redige CPF e salário em qualquer atributo antes de exportar,
  em qualquer ambiente — é a segunda camada de defesa, para o caso de um
  conteúdo escapar da aplicação.
- Os spans passam a existir por etapa (cache, busca, modelo), com os
  atributos GenAI na chamada ao modelo, e o span raiz continua carregando
  empresa e origem da resposta.
