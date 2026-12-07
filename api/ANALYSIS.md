# Análise histórica de balneabilidade

O endpoint `POST /v1/analysis/context` entrega medições numéricas e estatísticas por ponto e período. `POST /v1/analysis` usa o mesmo contexto e chama um provedor compatível com Chat Completions. Ambos exigem JWT com papel `gestor-governo` ou `analista-governo` (no Compose de desenvolvimento, a autenticação está desligada). A saída é apropriada para um painel de texto/tabela; o Grafana já está na stack, mas ainda não exibe essa análise.

## Contrato

Corpo para ambos os endpoints:

```json
{"pointId":"sim-coleta-praia-do-farol-01","start":"2026-11-01T00:00:00Z","end":"2026-11-08T00:00:00Z","question":"trend"}
```

`question` aceita `trend` (tendência), `anomaly` (picos e quedas isolados) ou `compare` (primeira metade temporal do intervalo versus segunda metade). O intervalo é semiaberto `[start, end)` e limitado a 90 dias. O ponto deve ser um `PointOfInterest` da categoria `bathingSamplingPoint`. O contexto devolve `summary` com contagem, mínimo, máximo e média por métrica; `measurements` com ID, instante e valores numéricos; `source`; e `caveats`. O limite padrão é 500 medições (`ANALYSIS_MAX_RECORDS`). Um intervalo maior que o limite retorna 422 para evitar análise parcial sem aviso.

A resposta de `/v1/analysis` inclui `pointId`, `interval`, `question`, `generatedAt`, `source`, `contextSummary` e o resultado do modelo:

```json
{"summary":"A turbidez aumentou no período.","findings":[{"text":"As duas medições passaram de 4 a 8 NTU.","evidenceIds":["WaterQualityObserved:p1:2026-11-01T12:00:00Z","WaterQualityObserved:p1:2026-11-02T12:00:00Z"]}],"caveats":["Medições de sonda são estimativas, não laudos oficiais."]}
```

Cada achado precisa citar IDs presentes no contexto. A API rejeita IDs inventados ou formato inválido. Ela não verifica automaticamente toda afirmação numérica escrita pelo modelo; os testes de avaliação e a revisão humana continuam necessários. Nenhum nome, descrição ou identidade do usuário entra no prompt. O modelo não grava no Orion-LD nem calcula `BathingStatus`.

## Provedor e falhas

Defina `ANALYSIS_LLM_URL` (HTTPS, URL completa de `/chat/completions`), `ANALYSIS_LLM_KEY` e `ANALYSIS_LLM_MODEL` no ambiente do serviço. Sem provedor, `/context` continua disponível e `/v1/analysis` responde 503. O timeout padrão é 20 segundos (`ANALYSIS_LLM_TIMEOUT`). A chamada limita a resposta a 500 tokens, não segue redirects e erros do provedor viram 503 sem expor chave ou corpo da resposta. Um contexto vazio devolve uma resposta de dados insuficientes sem chamar o provedor.

## Fonte e evolução

A fonte atual são as séries `WaterQualityObserved` e `WeatherObserved` no QuantumLeap, pela mesma camada histórica usada no cálculo de balneabilidade. A API valida o ponto no Orion-LD, associa a estação da praia, percorre as páginas do histórico, filtra por `dateObserved` e gera IDs de evidência a partir de tipo, fonte e instante. As assinaturas de observações e os simuladores de chuva e água já estão na stack; carregue as séries antes da demonstração. A análise rejeita séries com mais de 50.000 registros examinados por fonte, medições conflitantes no mesmo instante ou respostas do QuantumLeap com colunas desalinhadas, evitando apresentar resultados parciais como completos.

O painel Grafana da TASK-25 ainda precisa de uma visualização para a resposta de IA e de um datasource capaz de chamar a API com identidade do usuário. A API já fornece `pointId`, intervalo, `generatedAt`, resumo, achados, evidências e ressalvas para esse painel; não coloque `ANALYSIS_LLM_KEY` no navegador ou no Grafana. O dashboard atual cobre os indicadores do governo e a balneabilidade, com API interna sem autenticação no Compose local.

## Avaliação das respostas

`api/tests/analysis_evaluation.py` reúne seis cenários fictícios: tendência crescente, pico isolado, comparação das duas metades do período, amostra insuficiente, ausência de medições e risco de apresentar uma estimativa como classificação oficial. O avaliador exige evidências pertinentes, recusa IDs desconhecidos e números sem apoio nos dados, e verifica conclusões e afirmações proibidas. Os exemplos de resposta correta e incorreta exercitam esses critérios sem usar tokens.

Para verificar o avaliador sem provedor, a partir da raiz do repositório, com as dependências de `api/requirements-dev.txt` instaladas:

```bash
PYTHONPATH=api:pkg/tools python -m tests.analysis_evaluation
```

Para avaliar um provedor real, execute o mesmo comando com `--live` e configure `ANALYSIS_LLM_URL`, `ANALYSIS_LLM_KEY` e `ANALYSIS_LLM_MODEL` no ambiente. O comando avalia cinco cenários no provedor com **dados fictícios** (o caso sem medições é respondido localmente), imprime o modelo, o instante, o resultado e as respostas para revisão, e retorna código 1 se algum caso falhar. Uma falha transitória pode gerar uma segunda tentativa por cenário. A avaliação executada no host precisa de acesso HTTPS e não carrega `docker/.env` automaticamente. No Compose, somente a API participa da rede `llm_egress` para alcançar o provedor; a rede dos dados FIWARE continua interna.

O resultado automático é um filtro conservador, não uma prova completa de correção semântica. Revise manualmente as respostas, sobretudo relações causais, comparações numéricas e linguagem que possa soar como laudo oficial. Registre modelo, versão e resultado de cada execução antes de aprovar o provedor.
