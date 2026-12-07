# Análise histórica de balneabilidade

O endpoint `POST /v1/analysis/context` entrega medições numéricas e estatísticas por ponto e período. `POST /v1/analysis` usa o mesmo contexto e chama um provedor compatível com Chat Completions. Ambos exigem JWT com papel `gestor-governo` ou `analista-governo` (no Compose de desenvolvimento, a autenticação está desligada). A saída é apropriada para um painel de texto/tabela; o Grafana já está na stack, mas ainda não exibe essa análise.

## Contrato

Corpo para ambos os endpoints:

```json
{"pointId":"sim-coleta-praia-do-farol-01","start":"2026-11-01T00:00:00Z","end":"2026-11-08T00:00:00Z","question":"trend"}
```

`question` aceita `trend` (tendência), `anomaly` (picos e quedas isolados) ou `compare` (primeira metade temporal do intervalo versus segunda metade). O intervalo é semiaberto `[start, end)` e limitado a 90 dias. O ponto deve ser um `PointOfInterest` da categoria `bathingSamplingPoint`. O contexto devolve `summary` com contagem, mínimo, máximo, média e tendência por métrica; cobertura temporal e intervalos sem registro por série; `measurements` com ID, instante e valores numéricos; `source`; e `caveats`. O limite padrão é 500 medições (`ANALYSIS_MAX_RECORDS`). Um intervalo maior que o limite retorna 422 para evitar análise parcial sem aviso.

A tendência de turbidez, salinidade e precipitação usa a inclinação linear em unidades por dia e precisa de pelo menos três valores. `direction` é `increasing`, `decreasing`, `stable`, `mixed` quando os valores oscilam ou inclinação e mudança entre extremos divergem, ou `insufficient`. O resumo inclui os valores e IDs das leituras inicial e final; a interpretação deve considerar as demais medições e não tratar a inclinação como prova de causa. `missingMetricCounts` conta, por campo, registros existentes sem valor numérico utilizável; a cobertura temporal é por série e não substitui essa contagem. A duração do intervalo de precipitação é resumida, mas não recebe tendência por ser metadado da medição.

`coverage` informa `firstObserved`, `lastObserved`, cadência esperada, limiar de lacuna, contagem, maior duração e até cinco exemplos com IDs das leituras vizinhas. Um intervalo entre leituras é marcado quando excede 1,5 vez a cadência configurada. Os simuladores publicam água e chuva a cada 60 minutos; altere `ANALYSIS_WATER_CADENCE_MINUTES` e `ANALYSIS_WEATHER_CADENCE_MINUTES` para outras fontes. As bordas entre o período solicitado e a primeira/última leitura aparecem por `firstObserved`/`lastObserved`, mas não contam como lacunas entre leituras. `gapsTruncated` indica que há mais exemplos do que os cinco enviados. Lacunas significam ausência de registros, não diagnóstico de falha de sensor.

A resposta de `/v1/analysis` inclui `pointId`, `interval`, `question`, `generatedAt`, `source`, `contextSummary` e o resultado do modelo:

```json
{"summary":"A turbidez aumentou no período.","findings":[{"text":"As duas medições passaram de 4 a 8 NTU.","evidenceIds":["WaterQualityObserved:p1:2026-11-01T12:00:00Z","WaterQualityObserved:p1:2026-11-02T12:00:00Z"]}],"caveats":["Medições de sonda são estimativas, não laudos oficiais."]}
```

Cada achado precisa citar IDs presentes no contexto. A API rejeita IDs inventados ou formato inválido. Ela não verifica automaticamente toda afirmação numérica escrita pelo modelo; os testes de avaliação e a revisão humana continuam necessários. Nenhum nome, descrição ou identidade do usuário entra no prompt. O modelo não grava no Orion-LD nem calcula `BathingStatus`.

Para uma tabela do Grafana, `POST /v1/analysis?format=table` recebe o mesmo corpo, autorização e limites. A resposta é uma lista ordenada com resumo, achados e ressalvas (`section`, `text`, `evidenceIds`, `generatedAt`). A formatação usa uma única execução da análise por consulta.

## Provedor e falhas

Defina `ANALYSIS_LLM_URL` (HTTPS, URL completa de `/chat/completions`), `ANALYSIS_LLM_KEY` e `ANALYSIS_LLM_MODEL` no ambiente do serviço. Sem provedor, `/context` continua disponível e `/v1/analysis` responde 503 quando há medições. O prazo total da chamada ao provedor, incluindo uma eventual segunda tentativa, é 20 segundos por padrão (`ANALYSIS_LLM_TIMEOUT`). A resposta usa no máximo 800 tokens por padrão (`ANALYSIS_LLM_MAX_TOKENS`, aceito entre 200 e 2000), não segue redirects e erros de transporte do provedor viram 503 sem expor chave ou corpo da resposta. JSON incompleto ou inválido retorna 502. Um contexto vazio devolve uma resposta de dados insuficientes sem chamar o provedor, mesmo sem configuração de LLM.

## Resiliência e métricas

`POST /v1/analysis` aceita até 30 solicitações por minuto, incluindo períodos sem dados, e 2 simultâneas por processo, configuráveis por `ANALYSIS_REQUESTS_PER_MINUTE` e `ANALYSIS_MAX_INFLIGHT`. A admissão ocorre antes da consulta histórica para evitar que solicitações recusadas ocupem Orion/QuantumLeap. Cada tentativa HTTP ao provedor, inclusive o retry, consome também o orçamento separado `ANALYSIS_PROVIDER_CALLS_PER_MINUTE` (padrão 30). Os limites são globais para o processo da API; em uma instalação com várias réplicas, use também um limitador compartilhado no gateway. Quando um limite é atingido, a API retorna 429 com `Retry-After`. Consultas a `/context` e a balneabilidade não dependem desses limites nem do provedor.

Falhas 429 e 503 do provedor permitem no máximo uma segunda tentativa. Sem `Retry-After`, a espera é de 250 ms; com o cabeçalho, a espera informada é respeitada até 2 segundos. Se a espera for maior, não há retry nessa solicitação. Outros erros não são repetidos. Os logs registram apenas a classe da falha, sem chave, corpo da resposta ou prompt. `GET /v1/analysis/metrics` exige papel `gestor-governo` ou `analista-governo` e retorna contadores agregados por resultado (`success`, `no_data`, `provider_unavailable`, `invalid_response`, `context_error`, `internal_error`, `rate_limited`, `busy`, `cancelled`), tentativas HTTP acumuladas, solicitações em andamento e duração acumulada desde a admissão. Não inclui usuários, pontos, prompts ou credenciais. Os contadores são reiniciados quando o processo é reiniciado.

## Fonte e evolução

A fonte atual são as séries `WaterQualityObserved` e `WeatherObserved` no QuantumLeap, pela mesma camada histórica usada no cálculo de balneabilidade. A API valida o ponto no Orion-LD, associa a estação da praia, percorre as páginas do histórico, filtra por `dateObserved` e gera IDs de evidência a partir de tipo, fonte e instante. As assinaturas de observações e os simuladores de chuva e água já estão na stack; carregue as séries antes da demonstração. A análise rejeita séries com mais de 50.000 registros examinados por fonte, medições conflitantes no mesmo instante ou respostas do QuantumLeap com colunas desalinhadas, evitando apresentar resultados parciais como completos.

O Grafana provisiona o dashboard `/d/natal-analysis`, acessível pelo link no painel do governo. Ele usa o datasource Infinity para enviar uma única requisição `POST` à API com ID do ponto, tipo de pergunta e intervalo selecionados. A janela inicial é das últimas 12 horas; atualização automática fica desligada para evitar chamadas periódicas ao modelo. Abrir a página, alterar filtros ou atualizar manualmente faz uma nova análise. O ID inicial corresponde a um ponto criado por `simulator seed all`; substitua-o pelo ID de outro ponto se necessário. A chave `ANALYSIS_LLM_KEY` permanece somente no ambiente da API, nunca no Grafana ou no navegador. No Compose local, a autenticação da API está desligada. A integração com identidade real do usuário no Grafana depende da implantação do provedor OIDC e do encaminhamento de credenciais à API.

## Avaliação das respostas

`api/tests/analysis_evaluation.py` reúne seis cenários fictícios: tendência crescente, pico isolado, comparação das duas metades do período, amostra insuficiente, ausência de medições e risco de apresentar uma estimativa como classificação oficial. O avaliador exige evidências pertinentes, recusa IDs desconhecidos e números sem apoio nos dados, e verifica conclusões e afirmações proibidas. Os exemplos de resposta correta e incorreta exercitam esses critérios sem usar tokens.

Para verificar o avaliador sem provedor, a partir da raiz do repositório, com as dependências de `api/requirements-dev.txt` instaladas:

```bash
PYTHONPATH=api:pkg/tools python -m tests.analysis_evaluation
```

Para avaliar um provedor real, execute o mesmo comando com `--live` e configure `ANALYSIS_LLM_URL`, `ANALYSIS_LLM_KEY` e `ANALYSIS_LLM_MODEL` no ambiente. O comando avalia cinco cenários no provedor com **dados fictícios** (o caso sem medições é respondido localmente), imprime o modelo, o instante, o resultado e as respostas para revisão, e retorna código 1 se algum caso falhar. Uma falha transitória pode gerar uma segunda tentativa por cenário. A avaliação executada no host precisa de acesso HTTPS e não carrega `docker/.env` automaticamente. No Compose, somente a API participa da rede `llm_egress` para alcançar o provedor; a rede dos dados FIWARE continua interna.

O resultado automático é um filtro conservador, não uma prova completa de correção semântica. Revise manualmente as respostas, sobretudo relações causais, comparações numéricas e linguagem que possa soar como laudo oficial. Registre modelo, versão e resultado de cada execução antes de aprovar o provedor.
