# Plataforma para os setores de turismo cultura de Natal

Plataforma baseada em FIWARE que reúne, dados de hospedagem, restaurantes, eventos e balneabilidade de praias de Natal/RN. Integra três atores principa o governo; os prestadores de serviço e produtores culturais da cidade; e os turistas, visitantes e moradores que desejam estar por dentro da programação da cidade e exercerem seu direito à cidade.

## O que faz

- **Governo** acompanha, em um painel próprio, a disponibilidade e a ocupação de hotéis e restaurantes, a agenda de eventos e o estado de banho de cada praia. Pode utilizar da inteligência fornecida pela plataforma para tomar decisões de incentivo aos setores da cultura e do turismo. 
- **Prestadores** (hotelaria, bares e restaurantes, produtores culturais) mantêm os próprios dados pela API. Podem dar visibilidade aos seus trabalhos e negócios que movimentam e dão vida à cena cultural e de turismo de Natal.
- **Turistas** entram por cadastro com e-mail e senha e podem montar seus roteiros de turismo e se informar dos eventos e pontos de interesse disponíveis e mais procurados da cidade, através de uma interface possibilitada via LLM.

A plataforma gera roteiros e responde consultas informações como disponibilidade e informaoes de contato, não realiza reservas nem pagamentos.
 
## Fontes de dados

```
Fonte          Conteúdo                                                  Como entra
-------------  --------------------------------------------------------  ----------------------------------
Hotéis         disponibilidade agregada por tipo de quarto e noite,      API da plataforma
               capacidade (adultos e crianças), preço e endereço
Restaurantes   ocupação atual, capacidade, horário e endereço            API da plataforma
Eventos        de show em bar a congresso, com local, data e porte       API da plataforma
Balneabilidade laudo oficial (com validade) e estimativa por sondas      laudo pela API; sondas por MQTT
```

Os dados são simulados. Os simuladores geram dados realistas e os enviam pela API, no mesmo formato que um prestador usaria.


## Arquitetura

Nesta etapa, apenas o APISIX (`localhost:9080`), porta de entrada da API e do Keycloak, e o Grafana (`localhost:3000`) publicam portas em localhost; os demais componentes executam em rede interna.

```
EXTERNO      Governo · Clientes de API · Turista
                |
PERÍMETRO    Keycloak (identidade, papéis) · APISIX (gateway, valida JWT e papel) · Grafana (painel do governo)
                |
INTERNO      API da plataforma ──► Orion-LD (+ MongoDB)
             (única que escreve)         │ notifica
             Roteiros (LLM) ──► Provedor de LLM (externo)
                                         ▼
             Simuladores ─MQTT─► Mosquitto ─► IoT Agent JSON ─NGSI-LD─► Orion-LD
                                         QuantumLeap ─► CrateDB (histórico)
```

```
Componente           Papel
-------------------  ------------------------------------------------------------------
Orion-LD             Context Broker FIWARE (NGSI-LD): estado atual de todas as entidades
MongoDB              armazenamento do Orion-LD
IoT Agent JSON       converte as mensagens MQTT das sondas e estações em NGSI-LD
Mosquitto            broker MQTT
QuantumLeap          grava o histórico das entidades no CrateDB
CrateDB              série temporal (precipitação acumulada, tendências)
API da plataforma    cadastro e consulta, validação de esquema e do dono do registro
Serviço de roteiros  chat do turista; consulta a API e chama a LLM externa
Keycloak             provedor de identidade (OIDC/OAuth2), papéis, cadastro e login
APISIX               gateway: valida o JWT, autoriza por papel e rota, limita requisições
Grafana              painel de gestão do governo
```

Keycloak e APISIX não são Generic Enablers do FIWARE, mas foram escolhidos no lugar de Keyrock, e APISIX no lugar de Wilma, pela maior granularidade nos recursos de autorização e por serem mais usados fora do ecossistema FIWARE.

## Perfis de acesso

Turista · gestor de governo · analista de governo · hotelaria · bares e restaurantes · produtor cultural · fonte de dados (acesso de máquina).

O APISIX autoriza por papel, rota e verbo. O dono do registro é validado pela API, comparando o token com o campo `dataOwner` da entidade.

## Modelos de dados

Dez tipos de entidade NGSI-LD: cinco do Smart Data Models (com perfil e extensões) e cinco próprios. Restaurantes e bares são `PointOfInterest` com `category` `restaurant` ou `bar`.

```
Origem          Modelos
--------------  ---------------------------------------------------------------------
SDM             Beach, PointOfInterest, WaterQualityObserved, WeatherObserved, Event
Customizados    Hotel, RoomType, RoomAvailability, BathingReport, BathingStatus
```

Detalhes, atributos e relacionamentos em [`pkg/docs/modelos.md`](pkg/docs/modelos.md). O contexto, o vocabulário com o alinhamento ao schema.org (`Hotel`, `checkInTime`, `checkOutTime`), os schemas e os exemplos ficam em [`pkg/`](pkg/).

## Balneabilidade

O GET `/v1/bathing-status/{praia}` calcula o estado da praia no momento da consulta; a listagem aceita `beach`, `limit`, `offset` e `format=simple|normalized`. Um laudo vigente (`validFrom ≤ agora < validUntil`) prevalece; entre vários, vence o de maior `validFrom`. Sem laudo, a API usa a medição de água mais recente entre os pontos de coleta da praia (até 6 h) e a chuva da estação vinculada. Ambas as séries vêm do QuantumLeap e são ordenadas por `dateObserved`. A estimativa **não é laudo oficial** e nunca classifica a praia como `proper` ou `improper`. Na ausência de dados suficientes, retorna `basis=none` e `status=indeterminate`. A política detalhada está em [modelos.md](pkg/docs/modelos.md).

## Estrutura do repositório

```
pkg/           @context, catálogo de áreas, vocabulário schema.org, JSON Schemas, exemplos NGSI-LD e validador
docker/        Docker Compose da stack, Grafana provisionado e smoke test
api/           API da plataforma
simulators/    simuladores de hotéis, restaurantes e bares, eventos, praias, laudos, chuva e sondas
llm/           serviço de roteiros
docs/          arquitetura, modelos e decisões
```

## Como executar

Requisitos: Docker com Compose v2 e `vm.max_map_count` de pelo menos 262144 no host (exigência do CrateDB).

```bash
cd docker
cp .env.example .env
docker compose up -d --wait
./smoke-test.sh
```

A stack sobe Orion-LD, MongoDB, Mosquitto, IoT Agent JSON, CrateDB, QuantumLeap, o servidor de contextos, a API e o Grafana. Somente o Grafana publica `localhost:3000`. Configure a senha administrativa em `docker/.env` e abra [o painel do governo](http://localhost:3000/d/natal-government). O `smoke-test.sh` verifica a comunicação entre os serviços, exercita a API e carrega os exemplos de `pkg/` no Orion-LD. Detalhes dos indicadores e filtros estão em [`docker/README.md`](docker/README.md).

Testes da API (unitários, de contrato e de autenticação):

```bash
docker compose --profile test run --rm --build api-tests
```

O Keycloak (`http://localhost:9080/realms/natal`, pelo APISIX) traz o realm `natal` e o usuário de demonstração `demo`, senha `demo`; detalhes em [`docker/README.md`](docker/README.md#keycloak). A API exige token do Keycloak em todas as rotas, exceto `/health`. Os simuladores e o Grafana obtêm tokens próprios por `client_credentials`. O APISIX encaminha as requisições, e a validação do token fica na API.

### Rotas da API

```
Rota                                              Modelo NGSI-LD                  Papel para escrever
------------------------------------------------  ------------------------------  -------------------
/v1/hotels                                        Hotel                           hotelaria
/v1/hotels/{hotel}/room-types                     RoomType                        hotelaria
/v1/hotels/{hotel}/availability                   RoomAvailability                hotelaria
/v1/availability (busca por período e grupo)      RoomType e RoomAvailability     só leitura
/v1/restaurants, /v1/bars                         PointOfInterest (category)      bares-restaurantes
/v1/events                                        Event                           produtor-cultural
/v1/beaches                                       Beach                           gestor-governo
/v1/beaches/{praia}/history                       Beach + QuantumLeap (leitura)  só leitura
/v1/bathing-reports                               BathingReport                   gestor-governo
/v1/bathing-status                                BathingStatus calculado         só leitura
/v1/sampling-points, /v1/weather-stations         PointOfInterest (category)      gestor-governo
```

As rotas aceitam e devolvem um formato JSON simplificado; `?format=normalized` devolve NGSI-LD. `POST /v1/bathing-reports` recebe `id` no formato `<praia>:<laudo>`; `GET /v1/bathing-reports/{id}` consulta um laudo e `GET /v1/bathing-reports?beach=<praia>` filtra a lista. A rota de estado oferece `GET /v1/bathing-status` e `GET /v1/bathing-status/{praia}`, calculados na consulta. Toda rota exige token, exceto `/health`. Escrita exige o papel do recurso, e alteração e remoção exigem ser o dono do registro.

`GET /v1/beaches/{praia}/history?hours=24` (até 96 horas) relaciona a praia aos pontos de coleta e à estação meteorológica no Orion-LD e lê as séries `WaterQualityObserved` e `WeatherObserved` no QuantumLeap. A resposta usa `dateObserved`, separa as medições por ponto e não classifica a água como própria para banho. O painel do turista exibe turbidez, salinidade e chuva, com acesso aos valores individuais. Na carga de demonstração, o simulador publica inicialmente oito horas de água e 96 horas de chuva; a série cresce enquanto o simulador contínuo está em execução.

Para validar os modelos de dados:

```bash
pip install pyld jsonschema
python3 -I pkg/tools/validate.py
```

### Simuladores

Com a stack no ar, os simuladores carregam dados de hotéis, restaurantes e bares, eventos, praias e laudos pela API e verificam o resultado. Por padrão, são três laudos para seis praias; `SIM_REPORTS` limita a quantidade sem cobrir todas as praias. Os comandos rodam a partir da pasta `docker/`:

```bash
docker compose --profile sim run --rm --build simulator seed all
docker compose --profile sim run --rm simulator check all
```

Comandos, volumes e variáveis estão em [`simulators/README.md`](simulators/README.md).

### Análise histórica assistida por LLM

A API oferece `POST /v1/analysis/context` para medições e agregados numéricos e `POST /v1/analysis` para interpretação com evidências. O provedor é opcional; configuração, contrato, limites e dependências estão em [`api/ANALYSIS.md`](api/ANALYSIS.md).

O assistente de roteiros (`POST /v1/itineraries/chat`) conversa com o turista e monta roteiros e sugestões com os dados da plataforma, citando os registros usados. Contrato, cota por usuário e configuração estão em [`api/ITINERARIES.md`](api/ITINERARIES.md).

Com a stack e as medições simuladas carregadas, abra [a análise histórica no Grafana](http://localhost:3000/d/natal-analysis) ou siga o link no painel do governo. Defina `API_TENANT=natal` e `ANALYSIS_LLM_URL`, `ANALYSIS_LLM_KEY`, `ANALYSIS_LLM_MODEL` em `docker/.env` antes de iniciar a stack; a atualização automática do painel de IA fica desligada.

## Segurança e privacidade

- Apenas o perímetro é exposto; o acesso direto aos serviços internos é bloqueado.
- A API é a única que escreve no Orion-LD.
- Cadastro de turista por e-mail e senha, sem verificação de e-mail, com bloqueio temporário após senhas erradas.
- Nenhum identificador do usuário é enviado ao provedor de LLM.
- Textos cadastrados por terceiros (nome e descrição de hotéis, restaurantes e eventos) devem ser tratados como entrada não confiável pela LLM, por causa de injeção de prompt.
- O modelo de hospedagem não guarda hóspedes nem reservas, o que reduz a exposição de dados pessoais (LGPD).
- Segredos ficam fora do repositório.


## Limitações

- Dados simulados; coordenadas e nomes são ilustrativos.
- A estimativa de balneabilidade não substitui o laudo oficial.
- MongoDB e CrateDB rodam sem autenticação, acessíveis só pela rede interna.
- O Mosquitto exige senha, mas as senhas padrão são de demonstração.

## Licença

A definir.
