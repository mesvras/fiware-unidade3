# Análise histórica de balneabilidade

O endpoint `POST /v1/analysis/context` entrega medições numéricas e estatísticas por ponto e período. `POST /v1/analysis` usa o mesmo contexto e chama um provedor compatível com Chat Completions. Ambos exigem JWT com papel `gestor-governo` ou `analista-governo` (no Compose de desenvolvimento, a autenticação está desligada). A saída é apropriada para um painel de texto/tabela; o Grafana já está na stack, mas ainda não exibe essa análise.

## Contrato

Corpo para ambos os endpoints:

```json
{"pointId":"sim-coleta-praia-do-farol-01","start":"2026-11-01T00:00:00Z","end":"2026-11-08T00:00:00Z","question":"trend"}
```

`question` aceita `trend`, `anomaly` ou `compare`. O intervalo é semiaberto `[start, end)` e limitado a 90 dias. O ponto deve ser um `PointOfInterest` da categoria `bathingSamplingPoint`. O contexto devolve `summary` com contagem, mínimo, máximo e média por métrica; `measurements` com ID, instante e valores numéricos; `source`; e `caveats`. O limite padrão é 500 medições (`ANALYSIS_MAX_RECORDS`). Um intervalo maior que o limite retorna 422 para evitar análise parcial sem aviso.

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
