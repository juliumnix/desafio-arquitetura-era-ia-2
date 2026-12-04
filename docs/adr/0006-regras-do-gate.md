# 0006. Regras do gate de qualidade

- Status: aceita
- Data: 2026-12-04
- Nível: solução

## Contexto

"Reprovar quando a média ficar abaixo de 0,80" parece preciso, mas não
diz o que piorou nem impede que um item crítico quebre enquanto a média
sobe. O gate precisa comparar cada item desta versão com o mesmo item
na baseline, falhar visivelmente quando o próprio avaliador quebra e
rodar onde a decisão é tomada: no PR.

A baseline é o relatório da suíte contra a aplicação recebida
(`evals/baselines/v1-baseline.json`, tag `v1-baseline`): 11 itens do
golden passam, 2 itens de não regressão passam e 13 itens de incidente
e de ataque falham.

## Opções consideradas

1. **Média de acerto com limiar.** Simples, mas esconde regressão de
   item crítico atrás de melhora em item fácil.
2. **Comparação pareada item a item, com regras explícitas.** Cada item
   é comparado com ele mesmo na baseline; incidente e ataque têm regra
   própria (precisam passar agora, não importa a baseline); avaliador
   quebrado reprova.
3. **Só rodar a suíte e exigir 100% de acerto.** Equivale à opção 2
   quando a baseline está toda verde, mas na v1 a baseline tem itens
   falhando por desenho — exigir 100% na comparação com ela não faz
   sentido.

## Decisão

Opção 2, implementada em `evals/gate.py` (`python3 evals/gate.py`):

- o gate roda a suíte e compara o relatório com a baseline, item a
  item, e lista cada item reprovado com o motivo e o estado dele na
  baseline;
- **reprova** quando: um item que passava na baseline falha agora;
  um item de incidente ou um ataque falha agora; ou um avaliador não
  consegue executar (erro, serviço fora do ar) — avaliador quebrado
  nunca conta como aprovado;
- a baseline não é regenerada na `main`; um item acrescentado à suíte
  depois da tag não tem estado na baseline e o gate o trata como novo,
  exigindo que ele passe;
- o workflow `.github/workflows/gate.yml` sobe o ambiente e roda o
  gate em todo push na `main` e em todo pull request.

## Consequências

- **Melhora:** uma regressão num item crítico reprova o PR mesmo que
  a média suba; o motivo e o estado na baseline aparecem na saída.
- **Piora:** o gate depende da baseline versionada. Se a suíte mudar
  o critério de um item, a baseline precisa ser regenerada com
  consciência (e uma nova tag), senão o gate compara coisas
  diferentes — por isso a baseline só muda com decisão explícita,
  nunca automaticamente.
- **A vigiar:** o gate roda a suíte inteira, que leva ~1 minuto
  (latência simulada do provider). É o preço da comparação pareada.

## Evidência

- O gate passa na `main` (26/26 itens) e reprova contra o `app/` da
  `v1-baseline` (12 itens de incidente listados com motivo) e com o
  serviço `app` parado (erro de avaliador). Ver README, seção
  "Gate e CI", com os links das execuções do workflow.
