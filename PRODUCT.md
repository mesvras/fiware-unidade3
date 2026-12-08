# Roteiros de Natal

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Turistas planejando passeios em Natal, inclusive em uso móvel durante a viagem. O login também atende outros papéis humanos autorizados pela plataforma.

## Product Purpose

Reunir condições de banho, agenda, restaurantes e sugestões do assistente em uma experiência de consulta e planejamento de roteiro. O usuário deve conseguir distinguir informação oficial, estimativa e ausência de dados antes de decidir onde ir.

## Operating Context

O frontend é servido pela API em `/app/` e usa Keycloak com authorization code e PKCE. O assistente consulta os dados da plataforma e devolve fontes para as sugestões.

## Capabilities and Constraints

- A página inicial resume registros reais das rotas existentes; praias, eventos, restaurantes e roteiro têm páginas próprias. A navegação conserva o endereço da página no fragmento da URL.
- O painel deve usar as rotas existentes de praias, balneabilidade, eventos, restaurantes e assistente.
- O histórico de praias relaciona cada `Beach` aos pontos de coleta e à estação no Orion-LD e apresenta séries `WaterQualityObserved` e `WeatherObserved` do QuantumLeap pelo horário `dateObserved`.
- Apenas um laudo vigente (`basis=report`) pode classificar uma praia como própria ou imprópria. Estimativas e ausência de dados não equivalem a liberação para banho.
- O backend não persiste roteiros do turista. Seleções feitas na página são locais ao navegador e devem ser apresentadas como tal.
- O PDF fornecido é uma referência de interface com números e ações ilustrativas; não é fonte de dados operacionais.
- As fotografias da página inicial são imagens editoriais creditadas, não registros de entidades FIWARE.
- O redesign inclui a página principal e o tema de login e cadastro do Keycloak.
- A página Perfil mostra nome, e-mail e usuário da conta autenticada quando esses dados estão disponíveis no login.

## Brand Commitments

Nome da experiência: Roteiros de Natal. A referência visual fornecida pelo usuário estabelece uma linguagem editorial com papel claro, tipografia serifada para títulos, verde profundo e terracota.

## Evidence on Hand

Registros e estados reais vêm das rotas da API. A referência visual é `/Users/victorgomes/Downloads/Roteiros de Natal (1).pdf`.

## Product Principles

- Mostrar a origem e a validade dos dados que influenciam a decisão.
- Manter o assistente acessível sem esconder a exploração dos registros.
- Permitir recolher o assistente no desktop e retomar a conversa sem perder seu estado.
- Não apresentar dados de exemplo como fatos atuais.
