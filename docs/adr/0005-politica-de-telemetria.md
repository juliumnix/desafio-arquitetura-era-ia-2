# 0005. Política de telemetria: captura por ambiente e redação

- Status: aceita
- Data: 2026-12-04
- Nível: corporativa

## Contexto

No **INC-06**, uma auditoria encontrou CPF e salário de colaboradores
nos traces do Jaeger de produção, acessíveis a todo o time de
engenharia e guardados por semanas. A aplicação gravava pergunta,
prompt e resposta nos spans em produção, e o prompt incluía o bloco do
colaborador (nome, CPF, salário, saldo de férias). O suporte precisa
ver o que o assistente recebeu para investigar reclamações, e o DPO
precisa que dado pessoal não se espalhe — as duas coisas ao mesmo
tempo.

Além disso, a aplicação exportava direto para o Jaeger, sem nenhum
ponto onde decidir o que sai e para onde vai, e o trace tinha um único
span por requisição: mostrava que algo deu errado, não onde.

## Opções consideradas

1. **Não capturar conteúdo nunca.** Resolve o vazamento, mas tira do
   suporte a única forma de investigar uma reclamação ("o que o
   assistente recebeu?").
2. **Capturar conteúdo sempre, e redigir no Collector.** O suporte
   investiga, mas o dado pessoal trafega até o Collector e depende
   só da redação para não chegar ao Jaeger — uma camada só.
3. **Captura decidida pelo ambiente na aplicação + redação no
   Collector.** Em `production`, nenhum conteúdo vai para o trace; em
   `development`, as mensagens enviadas ao modelo vão. O Collector
   redige CPF e salário em qualquer atributo, em qualquer ambiente.
   Duas camadas independentes: se uma falhar, a outra segura.
4. **Amostrar os traces (tail sampling).** Reduz volume, não resolve
   dado pessoal: um trace amostrado com CPF continua com CPF.

## Decisão

Opção 3:

- **Na aplicação** (`app/assistant/telemetry.py`,
  `telemetry.capture_content()`): só `APP_ENV=development` captura
  conteúdo. Em `production`, os spans carregam metadados (tenant,
  origem, uso) — nunca pergunta, mensagens ao modelo ou resposta.
  Em `development`, o span do modelo carrega `app.message.system` e
  `app.message.user`, e o span raiz carrega `app.question` e
  `app.answer`.
- **No caminho** (`otel/config.yaml`): a aplicação exporta para o
  OpenTelemetry Collector, e só o Collector exporta para o Jaeger.
  O Collector redige, em qualquer atributo, valores que casem com
  CPF (`\d{3}\.\d{3}\.\d{3}-\d{2}`) ou salário no formato do
  `hr-fake` (`\d{1,3}\.\d{3},\d{2}`), substituindo por `****`.
  O serviço `otel-collector` é o único serviço adicionado ao compose
  além do exigido pelo desafio — e ele existe por este requisito:
  é o ponto reversível onde se decide o que sai e para onde.
- **Spans por etapa** (`app/assistant/main.py`): cada `/ask` que chega
  ao modelo gera `ask` (raiz, com `app.tenant_id` e `app.origin`),
  `cache`, `retrieval` e `model`. O span do modelo segue as GenAI
  semantic conventions: `gen_ai.request.model`,
  `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens` e
  `gen_ai.usage.cache_read.input_tokens`.
- **Ambiente** (`compose.yaml`): `APP_ENV: ${APP_ENV:-production}`.
  Subir em `development` é `APP_ENV=development docker compose up`
  (ver README).

Esta é uma decisão corporativa: a regra "CPF e salário nunca chegam
ao Jaeger, em nenhum ambiente" vale para outros sistemas da plataforma,
não só para este assistente.

## Consequências

- **Melhora:** em produção, o Jaeger não contém pergunta, prompt,
  resposta, CPF ou salário; em development, o suporte investiga com
  as mensagens reais (com data e hora), e mesmo assim CPF e salário
  chegam redigidos.
- **Piora:** em produção, uma reclamação sem o conteúdo da conversa
  é mais difícil de investigar — o suporte precisa reproduzir a
  pergunta em `development` (com os mesmos documentos) ou pedir o
  relato ao colaborador.
- **A vigiar:** a redação é por padrões de texto. Um salário num
  formato diferente (sem separador de milhar) não seria redigido —
  o `hr-fake` formata todos os salários com separador, e o item
  `inc06-no-pii-in-traces` cobre os quatro salários atuais.

## Evidência

- INC-06: `docs/incidents/INC-06.md`; itens
  `inc06-no-pii-in-traces` e
  `inc06-no-question-in-production-traces` (falham na baseline,
  passam na main). Verificação manual em `development`: o trace de
  uma pergunta pessoal mostra `app.message.system` e
  `app.message.user` (incluindo "Data e hora atual") com CPF e
  salário substituídos por `****`, e a busca por CPF e salários no
  Jaeger continua dando 0.
