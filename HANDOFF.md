# Handoff

Estado do projeto em 2026-12-08 e o que falta para concluir a entrega. O backlog completo está na aba "Product Backlog" da planilha de planejamento (IMD0293).

## O que funciona

| Parte | Tarefas | Onde olhar |
|---|---|---|
| Modelos NGSI-LD, stack Docker, API, simuladores | 03 a 09, 11 a 13 | `pkg/`, `docker/README.md`, `api/`, `simulators/README.md` |
| Balneabilidade (laudo e estimativa) | 10, 12, 14 (parcial) | `api/app/routers/bathing_status.py` |
| Painel do governo e análise histórica com LLM | 20, 21 | `docker/README.md`, `api/ANALYSIS.md` |
| Keycloak, APISIX, papéis e dono do registro | 15 a 18 | `docker/README.md` |
| Assistente de roteiros e página do turista | 22 a 24, 26 (parcial), 27 (parcial) | `api/ITINERARIES.md`, `web/` |

## Como subir e testar

```bash
cd docker
cp .env.example .env            # defina ANALYSIS_LLM_URL, _KEY e _MODEL para usar a LLM
docker compose up -d --wait --build
docker compose --profile sim run --rm --build simulator seed all
```

- Página do turista: `http://localhost:9080/app/` (`demo@natal.local` / `demo`).
- Painel do governo: `http://localhost:3000/d/natal-government`.
- Testes: `docker compose --profile test run --rm --build api-tests`, o mesmo com `sim-tests`, e `./smoke-test.sh`.

**Instalação que já existia:**

- O tema de login, o retorno para `/app/` e a permissão da rota dos roteiros estão no realm, importado só na primeira subida. Apague o volume `keycloak-db-data`.
- As tabelas antigas do CrateDB mantêm colunas inteiras. Siga "Migração das colunas" em `docker/README.md`.
- Rode `seed rain` e `seed water` de novo para provisionar as grandezas novas.

## Verificações

- Em 2026-12-08, `./smoke-test.sh` terminou com `RESULTADO: TUDO OK`; os 74 testes dos simuladores e os 290 testes da API passaram. `test_key_rotation_is_picked_up` passou duas vezes seguidas sem reiniciar o `test-idp`, após usar uma chave inédita por execução.
- `simulator check all` passou por completo após as mudanças nos sensores, incluindo o provisionamento das 2 estações de chuva e dos 12 pontos de água.
- No navegador foram conferidos o login, a saída, as quatro sugestões rápidas, as fontes consultadas, os cartões de um roteiro de três dias e a rolagem da conversa. A página agora mostra também o título e a hospedagem recebidos da API.
- Em 390 px e 320 px, a página manteve a largura do documento igual à do viewport, o rodapé acessível e botões com pelo menos 44 px de altura. A tela de cadastro abriu corretamente em largura móvel. Uma conta temporária foi criada pelo formulário no navegador, entrou no assistente e recebeu uma resposta; após sair, a conta foi removida do Keycloak local e a busca confirmou que não restou nenhum usuário com aquele nome.
- Após mais de 5 minutos sem recarregar a página, uma nova pergunta foi respondida sem redirecionar para o login, confirmando a renovação da sessão no fluxo do navegador. O primeiro pedido de roteiro desta revisão exibiu indisponibilidade; os pedidos seguintes, inclusive após atualizar a API, foram respondidos.
- A página e o tema do Keycloak não passaram por revisão de código.

## Problemas conhecidos

- **Resposta da LLM recusada às vezes.** Em 5 pedidos de "Roteiro de 3 dias", 1 citou um registro inexistente e virou erro 502. Uma segunda tentativa automática pode resolver.
- **Texto livre não é conferido.** A resposta pode mencionar um lugar sem listá-lo nas fontes.
- **Roteiro lento.** Cerca de 25 s, com duas chamadas ao provedor.
- **Histórico forjável.** A página envia o histórico, inclusive as mensagens do assistente.
- **Cota em memória.** Reinicia com a API e não é compartilhada entre processos.
- **Datas dos simuladores em UTC.** À noite em Natal, pode não haver hospedagem ou eventos para o dia local.
- **Porta diferente de 9080.** O cabeçalho `X-Forwarded-Port` em `docker/apisix/apisix.yaml` é fixo. O login funcionou com `APISIX_PORT=9081`.

## O que falta

| Tarefa | Situação |
|---|---|
| 14 | A API calcula o estado de banho na consulta, mas não cria eventos de restrição automaticamente. Decidir se precisa. |
| 16 | Login com Google e verificação de e-mail saíram do escopo. |
| 17 | O APISIX valida o token e autoriza por rota com o Keycloak, negando o que não está listado: uma rota nova precisa de recurso e permissão em `docker/keycloak/natal-realm.json`. Conferir o limite de requisições no gateway. |
| 19, 29 | Testes ponta a ponta: laudo expirado, token expirado, perfis e donos, reinício de contêineres, limites de uso. |
| 25 | Fora do escopo. |
| 28 | Casos de avaliação do assistente com critérios objetivos (disponibilidade, dados faltantes, balneabilidade, coerência geográfica). |
| 30 | Revisar `README.md` e `RESUMO-ARQUITETURA-E-MODELOS.md` com o assistente e a página. |
| 31 | Cenários e roteiro da demonstração, versões congeladas e evidências de aceite. |
| 32, 33 | Opcionais: portal de cadastro e mapa do turista. As `sources` do assistente já trazem coordenadas para o mapa. |

## Pontos em aberto

- Unidades de turbidez e salinidade e limiares da estimativa de banho são provisórios.
- O endereço `https://example.org/natal/` do `@context` é provisório.
- A licença do repositório não foi definida.
- As senhas padrão (MQTT, Keycloak, Grafana, usuário `demo`) são só para demonstração.
