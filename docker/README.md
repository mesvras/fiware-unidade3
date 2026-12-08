# Stack Docker

Orion-LD, MongoDB, Mosquitto, IoT Agent JSON, CrateDB, QuantumLeap, um servidor de contextos (nginx) e a API da plataforma em uma rede interna (`internal: true`). Só dois serviços publicam portas, ambas em localhost: o APISIX (`127.0.0.1:9080`, `APISIX_PORT`), porta de entrada da API e do Keycloak, e o Grafana (`127.0.0.1:3000`, `GRAFANA_PORT`). Os demais serviços não publicam portas.

## Como subir

```bash
cp .env.example .env
docker compose up -d --wait
docker compose ps
```

Para consultar o Orion-LD, use um container na mesma rede:

```bash
docker compose exec orion curl -s http://localhost:1026/ngsi-ld/ex/v1/version
```

## Painel do governo

Abra `http://localhost:3000/d/natal-government` após iniciar a stack. O Grafana e o plugin Infinity são fixados em versão na imagem, e a fonte de dados e o dashboard são provisionados a partir de `grafana/`. Configure `GRAFANA_ADMIN_USER`, `GRAFANA_ADMIN_PASSWORD` e, se necessário, `GRAFANA_PORT` no `.env`; sem definição, o ambiente local usa `admin/admin`. Não exponha essa porta fora de localhost. A integração de acesso com Keycloak/APISIX ainda não existe.

O link **Análise histórica com IA** abre `http://localhost:3000/d/natal-analysis`. Defina `API_TENANT=natal` no `.env` antes de subir a stack e execute `docker compose --profile sim run --rm --build simulator seed all`. Escolha o ponto de coleta, a análise e o período passado. Esse painel consulta a OpenAI por meio da API e não atualiza automaticamente; cada abertura, alteração de filtro ou atualização manual pode gerar uma nova chamada ao provedor. Os achados mostram os IDs das medições usadas. Veja `api/ANALYSIS.md` para contrato, limites e ressalvas.

O filtro **Área** vem de `pkg/areas.json`, compartilhado com os simuladores. Uma entidade é atribuída à zona quando sua coordenada cai no raio definido; fora das zonas, aparece apenas em **Todas**. O seletor de período começa em hoje e termina em 30 dias; filtra noites de hotéis e eventos sobrepostos à janela. Restaurantes e praias exibem o estado atual e são atualizados a cada cinco minutos, independentemente do período.

A ocupação hoteleira é **estimada** como `totalUnits - availableUnits`; tipos de quarto sem disponibilidade para uma noite não entram no cálculo daquela noite. Restaurantes mostram capacidade, ocupação e disponibilidade correntes. A agenda exclui cancelamentos e restrições de banho. No Geomap, a última observação é `collectionDate` do laudo vencedor ou `dateObserved` da medição de água usada na estimativa; fica vazia quando não há fonte válida. A resposta pública de `/v1/bathing-status` não foi alterada.

As consultas tabulares internas ficam em `/internal/government/{areas,hotels,restaurants,events,bathing}`. Elas exigem token com papel `gestor-governo` ou `analista-governo`. O Grafana consulta essas rotas somente pela rede interna, com o token do client `natal-grafana`, que o plugin Infinity obtém e renova no Keycloak (`client_credentials`).

## Keycloak

O Keycloak é o provedor de identidade. Ele fica só na rede interna, com os dados em um PostgreSQL próprio, e é acessado de fora pelo APISIX, em `http://localhost:9080/realms/natal`. Na primeira subida, ele importa o realm `natal` de `keycloak/natal-realm.json`. O arquivo só é lido quando o realm não existe: para aplicar uma mudança nele, apague o volume `keycloak-db-data` e suba a stack de novo.

O realm define:

- os sete papéis da matriz da API; `turista` é papel padrão de todo usuário cadastrado;
- cadastro e login por usuário ou e-mail e senha, sem verificação de e-mail e sem provedor externo;
- proteção contra força bruta: depois de 5 senhas erradas, a conta fica bloqueada por 1 minuto, com espera crescente até 15 minutos;
- o atributo `owner_id`, editável só pelo administrador, que vira a claim `owner_id` do token;
- a audiência `natal-api` em todos os tokens.

```
Client            Tipo                                   Uso
----------------  -------------------------------------  -----------------------------------------
natal-web         público, código de autorização e PKCE  aplicações web; redirecionamento para
                  (S256)                                 localhost:3000, localhost:5173 e a página
                                                         /app/ do gateway
natal-simulators  confidencial, client_credentials       simuladores; papel fonte-dados e
                                                         owner_id dev-owner
natal-grafana     confidencial, client_credentials       Grafana; papel analista-governo
```

Os segredos dos clients confidenciais e a senha do administrador vêm do `.env` (`KEYCLOAK_*`). Sem `.env`, o Compose usa valores fixos de desenvolvimento, conhecidos por estarem no repositório. Esses valores só são lidos na primeira subida: depois dela, mudar o `.env` não troca a senha do administrador nem os segredos dos clients. Para trocá-los, use o console de administração ou apague o volume `keycloak-db-data`. O console de administração (`/admin`) não passa pelo APISIX e fica fechado de fora. Para administrar o realm, use a CLI `kcadm.sh` dentro do contêiner. Primeiro, faça o login com as credenciais do administrador:

```bash
docker compose exec keycloak bash -c '/opt/keycloak/bin/kcadm.sh config credentials --server http://localhost:8080 --realm master --user "$KC_BOOTSTRAP_ADMIN_USERNAME" --password "$KC_BOOTSTRAP_ADMIN_PASSWORD"'
docker compose exec keycloak /opt/keycloak/bin/kcadm.sh get users -r natal --fields username
```

Todo token sai com `iss` igual a `http://localhost:9080/realms/natal`, inclusive os pedidos pela rede interna (`http://keycloak:8080`). `KC_HOSTNAME` fixa o endereço público, e o backchannel dinâmico deixa os serviços internos buscarem tokens e chaves pelo nome `keycloak`.

**Usuário de demonstração.** O realm cria o usuário `demo`, senha `demo` (e-mail `demo@natal.local`), com os papéis `gestor-governo`, `analista-governo` e `turista` e `owner_id` igual a `dev-owner`, o dono dos registros dos simuladores. A senha é fraca de propósito. Remova esse usuário do arquivo do realm em qualquer instalação que não seja de demonstração.

Os testes do realm ficam em `api/tests/test_keycloak.py` e rodam com os demais testes da API (`api-tests`).

## APISIX

O APISIX é a porta de entrada da plataforma, em `http://localhost:9080` (`APISIX_PORT`). Ele roda em modo standalone: as rotas ficam em `apisix/apisix.yaml`, sem etcd e sem Admin API. Mudanças no arquivo valem depois de `docker compose restart apisix`.

```
Caminho                    Destino           Observação
-------------------------  ----------------  -------------------------------------------
/health                    api:8000          só GET
/v1/*                      api:8000          rotas públicas da API
/realms/natal/*,           keycloak:8080     login, cadastro, tokens e arquivos estáticos
/resources/*                                 do realm natal
qualquer outro             404               inclui o realm master, /admin do Keycloak
                                             e /internal da API
```

Quem está na rede interna (simuladores, Grafana, testes) continua a chamar `http://api:8000` e `http://keycloak:8080` diretamente. Na rota do Keycloak, o APISIX substitui os cabeçalhos `X-Forwarded-*` enviados pelo cliente: o Keycloak vê o IP real de quem chamou o gateway e não aceita outro esquema ou outro host. O smoke test confere de fora as rotas abertas e as fechadas, inclusive caminhos com `..` codificado.

## API da plataforma

O serviço `api` é construído a partir de `api/Dockerfile`, com o repositório como contexto de build, porque a imagem inclui `pkg/` (schemas e `spec.py`). A API roda sem root, na porta 8000, sem publicar porta no host. Ela participa da rede interna de dados e da rede `llm_egress`, usada para acessar o provedor HTTPS quando `ANALYSIS_LLM_*` está configurado. A variável `API_TENANT` define o tenant NGSI-LD; vazia, usa o tenant padrão. A API usa uma só conexão com o Orion-LD (`ORION_MAX_CONNECTIONS`, padrão 1) e põe as requisições em fila; veja "Requisições simultâneas ao Orion-LD" abaixo. A análise LLM limita solicitações, tentativas HTTP ao provedor e concorrência com `ANALYSIS_REQUESTS_PER_MINUTE`, `ANALYSIS_PROVIDER_CALLS_PER_MINUTE` e `ANALYSIS_MAX_INFLIGHT`. A detecção de lacunas usa `ANALYSIS_WATER_CADENCE_MINUTES` e `ANALYSIS_WEATHER_CADENCE_MINUTES` (60 por padrão); veja `api/ANALYSIS.md` para o contrato e o endpoint de métricas.

### Autenticação e autorização

A API valida JWT emitidos pelo provedor OIDC (o Keycloak da stack), seguindo o JWT Cheat Sheet e o API Security Top 10 da OWASP:

- token só no cabeçalho `Authorization: Bearer`; assinatura validada com as chaves do JWKS configurado; os cabeçalhos `jku`, `x5u` e `jwk` do token são ignorados;
- só algoritmos assimétricos (`OIDC_ALGORITHMS`, padrão `RS256`); `none` e `HS*` são recusados, inclusive na configuração;
- `exp`, `iat`, `iss`, `aud` e `sub` obrigatórios, com tolerância de relógio de 30 s; tamanho máximo de 8 KB;
- cache do JWKS com nova busca limitada quando chega um `kid` desconhecido (rotação de chaves);
- todas as rotas exigem token, exceto `/health`; `/docs` e `/openapi.json` ficam fechados;
- escrita exige o papel do recurso (`realm_access.roles`); alteração e remoção exigem que o dono do token seja o `dataOwner` do registro; criar tipo de quarto ou disponibilidade exige ser dono do hotel;
- o `dataOwner` vem da claim `owner_id` (`OWNER_CLAIM`), ou de `sub` se ela faltar; o valor enviado pelo cliente é ignorado;
- 401 genérico com `WWW-Authenticate: Bearer`; 403 para papel ou dono errado; o motivo vai para o log, nunca o token; o log de acesso não grava query strings.

Matriz de papéis:

```
Papel               Escreve em                                             Lê
------------------  -----------------------------------------------------  -------------------------
turista             nada                                                   rotas /v1
hotelaria           /v1/hotels (e tipos de quarto e disponibilidade)       rotas /v1
bares-restaurantes  /v1/restaurants, /v1/bars                              rotas /v1
produtor-cultural   /v1/events                                             rotas /v1
gestor-governo      /v1/beaches, /v1/sampling-points,                      rotas /v1, /v1/analysis
                    /v1/weather-stations, /v1/bathing-reports              e /internal/government
analista-governo    nada                                                   rotas /v1, /v1/analysis
                                                                           e /internal/government
fonte-dados         todas as rotas de cadastro acima                       rotas /v1
```

Todo papel lê as rotas `/v1`, exceto `/v1/analysis`. Só `gestor-governo` e `analista-governo` acessam `/v1/analysis` e `/internal/government`. Um token sem nenhum desses papéis recebe 403 em todas as rotas. Alteração e remoção exigem também ser o dono do registro. `fonte-dados` é o papel de acesso de máquina, usado pelos simuladores.

```
Variável                  Padrão     Uso
------------------------  ---------  ------------------------------------------
AUTH_ENABLED              true       false só em desenvolvimento; registra aviso
OIDC_ISSUER               —          iss esperado (obrigatório)
OIDC_AUDIENCE             —          aud esperada (obrigatória)
OIDC_JWKS_URL             —          endereço do JWKS (obrigatório)
OIDC_ALGORITHMS           RS256      lista de algoritmos assimétricos
OWNER_CLAIM               owner_id   claim com o identificador do dono
JWT_CLOCK_SKEW_SECONDS    30         tolerância de relógio, de 0 a 120
JWKS_CACHE_SECONDS        300        validade do cache do JWKS
JWKS_MIN_REFRESH_SECONDS  30         intervalo mínimo entre buscas por kid novo
```

Com `AUTH_ENABLED=true`, a API não inicia se faltar emissor, audiência ou JWKS, ou se houver algoritmo inseguro. O serviço `api` do Compose usa o Keycloak: `OIDC_ISSUER=http://localhost:${APISIX_PORT}/realms/natal`, `OIDC_AUDIENCE=natal-api` e o JWKS pela rede interna (`http://keycloak:8080/realms/natal/protocol/openid-connect/certs`). Sem token válido, toda rota responde 401, exceto `/health`, e `/docs` e `/openapi.json` ficam fechados.

### Testes

Os testes rodam em um container na mesma rede, no perfil `test`. Os testes de contrato chamam o serviço `api` com um token do Keycloak obtido pelo client `natal-simulators`. O perfil também sobe `test-idp`, que gera chaves RSA em memória, publica o JWKS e emite tokens, e `api-auth`, uma segunda instância da API ligada a ele, usada nos testes de ataque ao JWT e da matriz de papéis:

```bash
docker compose --profile test run --rm --build api-tests
```

Os testes unitários dos simuladores não precisam da stack:

```bash
docker compose --profile test run --rm --build sim-tests
```

## Teste de fumaça

```bash
./smoke-test.sh
```

O script usa o tenant `smoketest` e remove tudo o que cria. Ele verifica:

- todos os serviços `healthy` e só o APISIX e o Grafana com porta publicada em localhost;
- 1000 PATCH no Orion-LD com 8 conexões simultâneas terminam sem erros de conexão e sem reinício do Orion-LD;
- uma medição MQTT passa pela IoT Agent e chega ao Orion-LD;
- uma assinatura leva o histórico do Orion-LD ao QuantumLeap e ao CrateDB;
- os 17 exemplos de `pkg/` entram por upsert em lote, voltam equivalentes na leitura e respondem às consultas por categoria, relacionamento, distância e janela de datas.

## Simuladores

O serviço `simulator` fica no perfil `sim` e só sobe com `run`. Ele roda na rede interna, sem porta publicada. Os cadastros usam a API (`http://api:8000`); chuva e água usam o IoT Agent e o Mosquitto. As variáveis `SIM_*` vêm do `.env` ou do ambiente do shell.

O serviço `observation-subscriptions` mantém assinaturas de `WeatherObserved` e `WaterQualityObserved` no Orion-LD apontando para `http://quantumleap:8668/v2/notify`, no tenant `API_TENANT`. Ele só fica saudável após provisionar ambas e as recria se forem removidas. O simulador espera esse serviço antes de publicar chuva ou água. Medições enviadas antes das assinaturas devem ser reenviadas com `seed rain` ou `seed water` para formar as séries históricas. O IoT Agent marca `observedAt` com a hora da ingestão; as horas originais dos dados retroativos estão em `dateObserved`.

A API usa `QUANTUMLEAP_URL` (no Compose, `http://quantumleap:8668`) para consultar a chuva da estação e a medição de água mais recente dos pontos quando calcula `/v1/bathing-status`. A consulta usa o tenant `NGSILD_TENANT`. Laudos vigentes são consultados no Orion-LD e têm prioridade.
Os limiares da estimativa podem ser ajustados com `ESTIMATE_TURBIDITY_MODERATE/HIGH`, `ESTIMATE_RAIN24_MODERATE/HIGH`, `ESTIMATE_RAIN72_MODERATE/HIGH` e `ESTIMATE_RAIN_COVERAGE`; os valores padrão estão em `api/app/config.py`.

O alvo `reports` gera laudos para parte das praias. Para executá-lo isoladamente, rode `seed beaches` antes; `seed all` já respeita essa ordem. A quantidade máxima vem de `SIM_REPORTS` (padrão 3).

```bash
docker compose --profile sim run --rm --build simulator seed all   # cria ou atualiza os dados
docker compose --profile sim run --rm simulator check all          # verifica os dados pela API
docker compose --profile sim run --rm simulator run                # altera os dados de forma contínua
```

Comandos, volumes e variáveis estão em [`simulators/README.md`](../simulators/README.md).

## Servidor de contextos

O serviço `context` serve os arquivos `.jsonld` de `pkg/` em `http://context/`. Os outros arquivos retornam 404. Ao servir, o nginx troca dois endereços que a rede interna não alcança:

```
Endereço no arquivo                                 Endereço servido
--------------------------------------------------  -------------------------------------------
https://example.org/natal/natal-context.jsonld      http://context/natal-context.jsonld
https://smartdatamodels.org/context.jsonld          http://context/ctx/sdm-merged-offline.jsonld
```

O namespace `https://example.org/natal/ns#` não muda, porque identifica os termos e não é baixado. Para consultar com o contexto do projeto, envie o cabeçalho `Link: <http://context/natal-context.jsonld>; rel="http://www.w3.org/ns/json-ld#context"; type="application/ld+json"`.

## Versões

```
Serviço    Imagem                              Variável
---------  ----------------------------------  -----------------
Orion-LD   quay.io/fiware/orion-ld:1.12.0      ORION_LD_VERSION
MongoDB    mongo:7.0.48                        MONGO_VERSION
Mosquitto  eclipse-mosquitto:2.0.22            MOSQUITTO_VERSION
IoT Agent  telefonicaiot/iotagent-json:3.14.0  IOTA_JSON_VERSION
CrateDB    crate:6.5.1                         CRATE_VERSION
QL         orchestracities/quantumleap:1.0.0   QUANTUMLEAP_VERSION
nginx      nginx:1.30.6-alpine                 NGINX_VERSION
Grafana    grafana/grafana:12.2.5             GRAFANA_VERSION
Infinity   yesoreyeram-infinity-datasource:4.1.8  fixo no Dockerfile
Keycloak   quay.io/keycloak/keycloak:26.8.2   KEYCLOAK_VERSION
Postgres   postgres:17.8-alpine               KEYCLOAK_DB_VERSION
```

O CrateDB exige `vm.max_map_count` de pelo menos 262144 no host (`sysctl vm.max_map_count`). O heap do CrateDB é definido por `CRATE_HEAP_SIZE` (padrão `1g`).

## Decisões e ressalvas

- **Orion-LD com `-mongocOnly`.** O driver padrão do Orion-LD usa o comando `OP_QUERY`, que o MongoDB removeu na versão 6.0. Com o driver padrão, o Orion-LD termina ao iniciar (`Unsupported OP_QUERY command: listDatabases`). A opção `-mongocOnly` desliga esse driver, usa só o driver C oficial (`mongoc`) e ativa a implementação nova das operações NGSI-LD, que o Orion-LD chama de experimental. A alternativa era o MongoDB 4.4 ou 5.0, que não têm suporte desde 2024.
- **Configuração do Orion-LD em `orion/orion.env`.** Cada opção de linha de comando do Orion-LD tem uma variável `ORIONLD_*` equivalente (veja `orionld -U`). O nível de log fica no `docker-compose.yml`, porque vem de `ORION_LD_LOG_LEVEL` no `.env`.
- **`ORIONLD_MONGO_HOST` no lugar de `ORIONLD_MONGO_URI`.** Na versão 1.12.0, o valor de `-dbURI` chega com um espaço no início e o Orion-LD o rejeita (`Invalid URI scheme " mongodb://"`).
- **Pool de threads HTTP desligado (`ORIONLD_TRQ_POOL_SIZE=0`).** Na versão 1.12.0, o padrão (`-1`) liga um pool de threads em que cada thread atende várias conexões. O Orion-LD guarda o estado da requisição em memória local da thread, e requisições intercaladas na mesma thread corrompem umas às outras. Com 2 ou mais PATCH simultâneos aparecem respostas 400, 404 e 207 indevidas. Com 3 ou mais, o Orion-LD aborta (`delayedFreeVec needs to be augmented`) e reinicia. Com o valor `0`, cada conexão tem a sua thread, e as requisições continuam a ser atendidas em paralelo. As versões em desenvolvimento do Orion-LD removeram o pool pelo mesmo motivo ([issue #1943](https://github.com/FIWARE/context.Orion-LD/issues/1943)). O teste de fumaça verifica esta configuração.
- **Requisições simultâneas ao Orion-LD.** Mesmo sem o pool, com 2 ou mais conexões simultâneas, algumas requisições falham na tradução dos termos pelo `@context`. Um GET devolve um atributo com o nome expandido (`https://example.org/natal/ns#availableUnits` no lugar de `availableUnits`), e um PATCH responde 404 ou 207 para uma entidade que existe. Em testes com GET seguido de PATCH em entidades diferentes, a taxa foi de cerca de 1 em 12000 pares com 2 conexões e de 1 em 2000 com 4 a 8 conexões. Com 1 conexão, o erro não apareceu em 12000 pares. A causa não foi identificada, e a versão em desenvolvimento do Orion-LD tem o mesmo comportamento. Por isso, a API usa uma só conexão com o Orion-LD (`ORION_MAX_CONNECTIONS=1`). A IoT Agent e o QuantumLeap acessam o Orion-LD por conexões próprias.
- **MongoDB sem autenticação.** O banco só é acessível pela rede interna. Ative a autenticação antes de expor o ambiente.
- **Core context.** Ao iniciar, o Orion-LD tenta baixar o core context NGSI-LD da internet. Sem acesso, ele usa a cópia embutida e registra erros no log. O comportamento é esperado.
- **Autenticação do Mosquitto.** O broker recusa conexões anônimas. O usuário `iot-agent` lê os tópicos (`MQTT_IOTA_PASSWORD`), e o usuário `devices`, usado pelos simuladores, só publica em `/<apikey>/<device_id>/attrs` (`MQTT_DEVICES_PASSWORD`). As permissões estão em `mosquitto/acl`. As senhas padrão são de demonstração e estão no repositório; troque-as antes de expor o ambiente. A conexão não usa TLS e fica restrita à rede interna.
- **Contexto da IoT Agent.** A IoT Agent envia as medições com `Content-Type: application/ld+json` e precisa de `IOTA_JSON_LD_CONTEXT`. Sem ela, o Orion-LD recusa o upsert (`no @context in payload`). O valor padrão é o core context `v1.8`, que o Orion-LD tem embutido e por isso não precisa baixar. Outro endereço de core context faz o Orion-LD tentar baixá-lo e falhar.
- **AMQP desligado.** A IoT Agent tenta conectar a um AMQP local se ele não for desligado (`IOTA_AMQP_DISABLED`).
- **Provisionamento na IoT Agent.** O grupo de serviço precisa de `resource: /iot/json`, e o dispositivo precisa da `apikey` do grupo. Sem isso, a IoT Agent não encontra o dispositivo (`MEASURES-004: Device not found`). O tópico MQTT é `/<apikey>/<device_id>/attrs`. O `fiware-service` do provisionamento vira o tenant NGSI-LD (`NGSILD-Tenant`) no Orion-LD.
- **IoT Agent 3.14.** A conexão com o MongoDB usa `IOTA_MONGO_URI`. As variáveis separadas de host, porta e banco não são mais aceitas.
- **CrateDB sem senha.** O QuantumLeap usa o usuário padrão `crate`, sem senha, e o banco só é acessível pela rede interna.
- **Tipo das colunas no QuantumLeap.** O QuantumLeap cria cada coluna com o tipo do valor da primeira notificação e não o muda depois. Um valor `25.0` chega em JSON como `25`, a coluna vira `bigint` e um `26.5` posterior é truncado. Por isso, o serviço `observation-subscriptions` cria as tabelas de `WeatherObserved` e `WaterQualityObserved` com colunas `DOUBLE` e registra os metadados delas antes de criar as assinaturas. Um atributo numérico novo precisa entrar em `quantumleap/create-observation-tables.sh`; tabelas que já existem só o recebem pela migração abaixo.
- **Migração das colunas.** Tabelas criadas pelo próprio QuantumLeap mantêm o tipo antigo, e o serviço registra um `AVISO` no log. Para recriá-las, o histórico dessas medições é apagado. A IoT Agent fica parada durante a troca, para nenhuma medição recriar uma tabela. Com `API_TENANT=natal`:

  ```bash
  docker compose stop iot-agent
  for stmt in \
    "drop table if exists mtnatal.etweatherobserved" \
    "drop table if exists mtnatal.etwaterqualityobserved" \
    "delete from doc.md_ets_metadata where table_name like '%mtnatal%observed%'"; do
    docker compose exec -T crate crash -c "$stmt"
  done
  docker compose up -d --wait --force-recreate observation-subscriptions
  docker compose up -d --wait iot-agent
  ```

  Depois, rode `seed rain` e `seed water` para publicar as medições de novo.
- **Remoção no QuantumLeap.** `DELETE /v2/types/<tipo>` apaga as linhas, mas mantém a tabela e o tipo das colunas. Para recriar uma tabela, remova-a no CrateDB (`DROP TABLE mt<tenant>.et<tipo>`) e apague as linhas dela em `doc.md_ets_metadata`.
- **Consulta por data no Orion-LD.** O Orion-LD 1.12 guarda um valor `{"@type": "DateTime", "@value": "..."}` como objeto e não compara datas como datas. Use `q=startDate[@value]>="2026-12-20T00:00:00Z"`, com a data entre aspas. A comparação é de texto e só respeita a ordem do tempo porque todas as datas estão em UTC, no mesmo formato.
- **`GET /ngsi-ld/v1/types` trava com tenant vazio.** No Orion-LD 1.12 com `-mongocOnly`, a rota não responde quando o tenant existe mas não tem entidades, inclusive no tenant padrão. Com entidades, ela responde normalmente. Evite essa rota ou use limite de tempo.
- **Não apague o banco de um tenant com o Orion-LD rodando.** O Orion-LD guarda em memória que o tenant existe e não recria os índices, entre eles o geográfico. As consultas por distância passam a falhar. Para limpar, remova as entidades pela API ou reinicie o Orion-LD depois.
- **Listas de um elemento.** O Orion-LD grava e devolve uma lista de um elemento como valor simples: `["restaurant"]` volta como `"restaurant"`. A API devolve esses atributos como lista de novo, de acordo com o `spec.py`.
- **`observedAt` com milissegundos.** O Orion-LD devolve `2026-12-20T22:00:00Z` como `2026-12-20T22:00:00.000Z`. É o mesmo instante.
