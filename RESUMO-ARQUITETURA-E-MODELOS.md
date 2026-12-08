# Resumo: arquitetura e modelos de dados

Data: 2026-11-14. Resume o que foi decidido na conversa sobre a plataforma de turismo e cultura de Natal: escopo, arquitetura (com os Generic Enablers), segurança, modelos de dados e backlog.

## 1. Escopo atual

Plataforma que liga três públicos: governo (incentiva turismo e cultura; precisa de painel de gestão próprio), prestadores (hotéis, bares e restaurantes, produtores culturais de eventos pequenos e grandes) e turistas (geram roteiros e acessam informações via chat com LLM;).

```
Fonte           Dado                                                      Entrada
--------------  --------------------------------------------------------  ----------------------------
Hotéis          disponibilidade agregada por tipo de quarto e noite       API da plataforma
Restaurantes    ocupação atual, capacidade, endereço                      API da plataforma
Eventos         show em bar, congresso, evento comunitário, etc           API da plataforma
Balneabilidade  laudo oficial e estimativa por sondas                     laudo pela API; sondas por MQTT
```

Decisões de escopo:

- Dados simulados e realistas, enviados pela API no mesmo formato que um prestador usaria.
- A plataforma só responde consultas de disponibilidade; não há reserva. Guardar disponibilidade agregada.
- A balneabilidade aceita dois formatos de fonte (laudo e estimativa) e consolida em um estado por praia. Laudo válido prevalece; a estimativa não é laudo oficial.
- O turista precisa logar, por cadastro próprio com e-mail e senha. O login Google foi retirado do escopo.
- Portal de cadastro para prestadores e mapa do turista são itens opcionais ("nice to have").

## 2. Segurança: Keycloak e APISIX

O que foi comparado: Keyrock (FIWARE) com Wilma (PEP proxy) e, para regras mais finas, AuthZForce, contra Keycloak com um gateway.

```
Aspecto                   Keyrock + Wilma                              Keycloak + APISIX
------------------------  -------------------------------------------  --------------------------------------------
Integração com FIWARE     nativa                                       por JWT/OIDC, sem GE específico
Login social (Google)     não nativo                                   suportado
Autorização granular      nível 2 (verbo e caminho); nível 3 exige     papéis, grupos/atributos e authorization
                          AuthZForce e customização do PEP             services
Uso fora do FIWARE        pequeno                                      amplo
```

Decisão: **Keycloak como provedor de identidade e APISIX como gateway (PEP)**.

Pontos de projeto:

- As requisições do usuário chegam ao gateway no perímetro; ele valida o JWT (localmente, por JWKS) e autoriza por papel, rota e verbo. A validação local limita a revogação ao tempo de vida do token.
- O gateway faz só controle grosso. As regras de controle de acesso são aplicadas pela API, validando uma claim do token com o campo `dataOwner` do registro.
- Clientes: público com PKCE (web e mobile) e confidencial com `client_credentials` (simuladores e fontes de laudo).
- Login só por e-mail e senha, sem provedor externo e sem verificação de e-mail; o login Google e o captcha saíram do escopo.
- Controle de abuso: bloqueio temporário após senhas erradas, limite por usuário, cota de custo da LLM.

Papéis: turista, gestor de governo, analista de governo, hotelaria, bares e restaurantes, produtor cultural e fonte de dados (acesso de máquina).

## 3. Arquitetura de comunicações

Apenas o perímetro é exposto. A API da plataforma é a única com permissão de escrita no Orion-LD.

```
EXTERNO      Governo · Clientes de API · Turista
                |
PERÍMETRO    Keycloak · APISIX · Grafana
                |
INTERNO      API da plataforma ──► Orion-LD (+ MongoDB)
             Roteiros (LLM) ──► Provedor de LLM (externo, HTTPS)
             Simuladores ─MQTT─► Mosquitto ─► IoT Agent JSON ─NGSI-LD─► Orion-LD
             Orion-LD ─notifica─► QuantumLeap ─► CrateDB
```

```
De                  Para               Protocolo / conteúdo
------------------  -----------------  --------------------------------------
Governo             Grafana            HTTPS
Clientes de API     APISIX             JWT Bearer
Turista             APISIX             JWT Bearer
APISIX              Keycloak           JWKS · UMA
APISIX              API da plataforma  REST · JWT
APISIX              Roteiros (LLM)     HTTPS · JWT
Roteiros            API da plataforma  consulta
Roteiros            Provedor de LLM    HTTPS
Grafana             API da plataforma  consulta
API da plataforma   Orion-LD           NGSI-LD
API da plataforma   QuantumLeap        consulta de histórico
Simuladores         Mosquitto          MQTT
Mosquitto           IoT Agent JSON     MQTT
IoT Agent JSON      Orion-LD           NGSI-LD
Orion-LD            QuantumLeap        notificação
QuantumLeap         CrateDB            gravação
```

### Componentes e Generic Enablers

```
Componente           Tipo                       Função
-------------------  -------------------------  ---------------------------------------------------
Orion-LD             GE FIWARE (Context Broker) estado atual das entidades, NGSI-LD
IoT Agent JSON       GE FIWARE                  MQTT das sondas e da estação para NGSI-LD
QuantumLeap          GE FIWARE                  histórico das entidades
MongoDB              apoio do Orion-LD          armazenamento do estado atual
CrateDB              apoio do QuantumLeap       série temporal
Mosquitto            broker MQTT                transporte das medições
Keycloak             fora do FIWARE             identidade, papéis, cadastro e login
APISIX               fora do FIWARE             gateway e PEP
Grafana              fora do FIWARE             painel do governo
API da plataforma    própria                    cadastro, consulta, validação, consolidação
Serviço de roteiros  próprio                    chat do turista e chamada à LLM
```


## 4. Modelos de dados escolhidos

Dez tipos NGSI-LD: cinco do Smart Data Models (SDM), com perfil e extensões, e cinco customizados. Não existe modelo oficial de hotel nem de estado de banho. Restaurante e bar usam o PointOfInterest do SDM.

```
Modelo                Fonte                                             Extensões do projeto
--------------------  ------------------------------------------------  ------------------------------------------
Beach                 SDM PointOfInterest/Beach                         refWeatherStation, dataOwner
PointOfInterest       SDM PointOfInterest/PointOfInterest               category bathingSamplingPoint, weatherStation,
                                                                        restaurant e bar; refBeach, availabilityLevel,
                                                                        cuisine, dataOwner
WaterQualityObserved  SDM WaterQuality/WaterQualityObserved             dataOwner; turbidity e salinity obrigatórias
WeatherObserved       SDM Weather/WeatherObserved                       precipitationIntervalMinutes, dataOwner
Event                 SDM TourismDestinations/Event                     eventScale, venueName, conference,
                                                                        bathingRestriction, dataOwner
Hotel                 Customizado                                       —
RoomType              Customizado                                       —
RoomAvailability      Customizado                                       —
BathingReport         Customizado                                       —
BathingStatus         Customizado                                       —
```

Relacionamentos (o filho aponta para o pai; o pai não guarda lista de filhos):

```
Origem                Atributo            Destino
--------------------  ------------------  -----------------------------------------
RoomType              refHotel            Hotel
RoomAvailability      refHotel            Hotel
RoomAvailability      refRoomType         RoomType
Event                 refPointOfInterest  Beach ou PointOfInterest
Beach                 refWeatherStation   PointOfInterest (weatherStation)
PointOfInterest       refBeach            Beach
WaterQualityObserved  refPointOfInterest  PointOfInterest (bathingSamplingPoint)
WeatherObserved       refPointOfInterest  PointOfInterest (weatherStation)
BathingReport         refBeach            Beach
BathingReport         refPointOfInterest  PointOfInterest (bathingSamplingPoint)
BathingStatus         refBeach            Beach
BathingStatus         refBathingReport    BathingReport
```

Decisões de modelagem:

- `RoomAvailability` guarda unidades livres e preço por tipo de quarto e noite, sem hóspede nem reserva.
- Restrição de banho é um `Event` com categoria `bathingRestriction`, apontando para a praia.
- `BathingStatus` é uma entidade por praia, atualizada no lugar. Seus campos `status` (`proper`, `improper`, `alert`, `indeterminate`) e `basis` (`report`, `estimate`, `none`) impedem tratar estimativa como laudo.
- Todo registro de prestador, governo ou fonte tem `dataOwner`, preenchido pela API a partir do token.
- `natal-vocab.jsonld` alinha ao schema.org só os termos de significado fiel: `Hotel` (`schema:Hotel`), `checkInTime` e `checkOutTime` (`schema:checkinTime` e `schema:checkoutTime`). Hotel continua tipo próprio: o SDM não tem modelo de hospedagem (verificado em `incubated`, `SmartDestination`, `CrossSector`, `TourismDestinations` e `PointOfInterest`).
- Datas em UTC com valor tipado (`DateTime`, `Date`). Valores `DateTime` usam o formato `AAAA-MM-DDTHH:MM:SSZ`, sem frações de segundo, porque o Orion-LD compara datas como texto; `observedAt` aceita frações, porque a IoT Agent gera milissegundos; coordenadas `[longitude, latitude]`; preços com sub-atributo `currency`; `occupancy` com `observedAt`.


## 5. Backlog alternativo

Aba "Product Backlog - Alternativa" da planilha de planejamento: 31 tarefas em três sprints (27 h, 29 h e 27 h) e 2 itens opcionais (portal de cadastro 8 h, mapa do turista 6 h). As abas originais não foram alteradas. As TASK-03 a TASK-09 estão concluídas: modelos de dados, stack Docker, API e simuladores de hotéis, restaurantes e bares, eventos e praias.

## 6. Pontos em aberto

- Confirmar com os dados reais as unidades de turbidez (NTU) e salinidade (PSU).
- Definir na TASK-10 qual `status` uma estimativa produz, os limiares de `availabilityLevel` e se a estimativa usa `WaterQualityPredicted` do SDM.
- Na TASK-13, criar as tabelas do CrateDB com colunas `DOUBLE` antes da primeira notificação; o QuantumLeap fixa o tipo da coluna pelo primeiro valor e trunca decimais.
- `cuisine` é texto livre e o filtro compara o valor exato; avaliar lista fechada ou padronização do texto. Os simuladores usam uma lista fixa em minúsculas.
- Se a TASK-10 mudar o limiar de `availabilityLevel`, ajustar o `check restaurants` dos simuladores, que usa 70%.
- Com 2 ou mais requisições simultâneas, o Orion-LD 1.12 às vezes falha na tradução dos termos pelo `@context` (atributo devolvido com o nome expandido, 404 ou 207 indevidos). A causa não foi identificada, e a versão em desenvolvimento tem o mesmo comportamento. Avaliar um relato ao projeto Orion-LD com um caso que reproduz o erro.

## 7. Decisões registradas

- QuantumLeap e CrateDB continuam no escopo.
- A stack da TASK-04 usa Orion-LD 1.12.0 com `-mongocOnly` e MongoDB 7. O driver padrão do Orion-LD não funciona com MongoDB 6 ou superior.
- Os 17 exemplos foram testados em um Orion-LD real pelo `docker/smoke-test.sh`: upsert, leitura de volta e consultas por categoria, relacionamento, distância e janela de datas.
- O endereço provisório `https://example.org/natal/` do `@context` fica como está.
- Os valores extras de `category` ficam como extensão do projeto. Só `Event.category` conflita com o SDM, por ter enum fechado: os valores `conference` (congressos) e `bathingRestriction` não existem nele. O `category` do `PointOfInterest` é texto livre no SDM, então `bathingSamplingPoint`, `weatherStation`, `restaurant` e `bar` não conflitam. O conflito é aceito.
- A API (TASK-05) usa Python 3.14 com FastAPI, fica em `api/` neste repositório e é a única que escreve no Orion-LD.
- A API expõe rotas por domínio (`/v1/hotels`, `/v1/restaurants`, `/v1/events`...) sobre um motor comum guiado pelo `spec.py`: conversão do formato simplificado para NGSI-LD, validação com os schemas e as regras de `pkg/tools/checks.py`, e busca no Orion-LD das entidades referenciadas.
- A API calcula `availabilityLevel` de restaurantes e bares a partir de `occupancy` e `capacity` (limiar de `limited` em 70%, configurável).
- Consultas por data usam a forma `atributo[@value]` com texto entre aspas, porque o Orion-LD 1.12 compara datas como texto; a agenda filtra eventos por sobreposição à janela.
- Autenticação por JWT conforme OWASP: algoritmos assimétricos, claims obrigatórias, JWKS com rotação, negação por padrão, autorização por papel e por dono do registro (`dataOwner` vindo de `owner_id` ou `sub`).
- Matriz de papéis (TASK-15): hotelaria escreve em hotéis; bares-restaurantes em restaurantes e bares; produtor-cultural em eventos; gestor-governo em praias, pontos de coleta, estações e laudos de balneabilidade; fonte-dados, o acesso de máquina, escreve em todas essas rotas; turista e analista-governo não escrevem. Todo papel lê as rotas `/v1`; a análise histórica e as rotas internas do painel exigem gestor-governo ou analista-governo.
- O Orion-LD roda com o pool de threads HTTP desligado (`ORIONLD_TRQ_POOL_SIZE=0`, uma thread por conexão), porque o pool padrão da 1.12 corrompe requisições simultâneas e derruba o Orion-LD. A API usa uma só conexão com o Orion-LD (`ORION_MAX_CONNECTIONS=1`), por causa da falha residual descrita nos pontos em aberto.
- Simuladores (TASK-06 a TASK-09 e laudos) em Python, em `simulators/`, como clientes da API: usam o formato simplificado e não acessam o Orion-LD. Geografia e nomes são fictícios, em cinco zonas de Natal compartilhadas por hotéis, restaurantes e bares. Os registros têm ids com prefixo `sim-` e ficam no tenant padrão. Os dados são reprodutíveis pela semente e pela data inicial, e o `seed` é idempotente. O alvo `reports` cadastra laudos para parte das praias, sem atualizar `BathingStatus`.
- A categoria `conference` foi adicionada a `Event.category` como extensão do projeto, para congressos.
- Keycloak 26 com PostgreSQL próprio (TASK-16). O realm `natal` vem de um arquivo importado na primeira subida. O login é por e-mail e senha, sem provedor externo e sem verificação de e-mail. `turista` é papel padrão, e a conta fica bloqueada por um tempo após senhas erradas. Os tokens levam a audiência `natal-api`, os papéis do realm e a claim `owner_id`. O usuário `demo` (senha `demo`) existe só para a demonstração.
- A API exige token do Keycloak em todas as rotas, exceto `/health`. Simuladores e Grafana usam clients próprios com `client_credentials`; o login dos usuários do Grafana pelo Keycloak fica para depois.
- A mitigação de injeção de prompt por dados de terceiros (TASK-25) saiu do escopo.
