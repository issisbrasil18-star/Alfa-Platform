# Alfa-Platform

Consolidação incremental, **PAPER_ONLY**. Este repositório não está pronto para operar em produção nem em capital real. Foi criado a partir de fontes reais disponíveis, sem inventar módulos ausentes. O repositório é privado por padrão.

## Conteúdo verificado

| Caminho | Origem | Estado |
|---|---|---|
| `modules/qsx-aos/` | `issisbrasil18-star/qsx-aos-core`, commit `ad237a55c3ec`, cópia de 23/09/2026 | Núcleo de pesquisa, Risk Governor, simulador paper, EventStore SQLite, State Engine, contratos, observabilidade; 83 testes passam. |
| `modules/zeus/` | `issisbrasil18-star/Agente-Zeus`, commit `53f3ab14feb8` | Dashboard Flask legado, carteira SQLite, preços públicos via CoinGecko. Não está conectado ao núcleo. |
| `modules/alfa-omega/` | `issisbrasil18-star/Agente-Alfa-omega`, commit `54fe07574d7f` | Dashboard Flask legado; nesta revisão seu conteúdo `dashboard/` é idêntico ao do Zeus. Não está conectado ao núcleo. |
| `docker/` + `docker-compose.yml` | Adicionados nesta consolidação | Configuração para executar **somente a API de observabilidade read-only** do QSX-AOS. Bind em `127.0.0.1`; não disponibiliza rota de envio de ordens. Docker não está instalado neste ambiente, portanto o build do contêiner ainda não foi verificado. |

As fontes originais não foram apagadas nem arquivadas. Suas licenças e históricos continuam nos repositórios de origem. Este commit é cópia de snapshot, não preserva histórico separado por módulo.

## Lacunas para o projeto completo

- **`frontend/Tucatreder/`**: fonte não localizada nos repositórios GitHub acessíveis, nos anexos desta conversa nem entre os apps Base44 listados. É necessário receber o link/arquivo ou acesso à origem. O diretório não foi preenchido com um frontend falso.
- **`modules/alfa-mega/`**: o único repositório com esse nome era vazio, agora renomeado para Alfa-Platform. Não há fonte recuperável para esse módulo.
- **`backend/api/`, `backend/services/`, `backend/risk/`, `backend/execution/`, `backend/governance/`**: ainda não há interface integradora entre Tucatreder, Alfa Ômega, Zeus e QSX-AOS. O core permanece como autoridade única de risco e execução simulada. Sem rotas de ordem nesta primeira entrega.
- **PostgreSQL e `database/`**: não implementados. O EventStore existente usa SQLite WAL + synchronous FULL; o dashboard legado também usa SQLite. Não se deve anunciar PostgreSQL como conectado ou adicionar uma instância vazia sem migração, teste e recovery.
- **`contracts/`, `event-store/`, `audit/`, `tests/` na raiz**: os contratos v1, EventStore, auditoria e testes existentes ficam em `modules/qsx-aos/`. Ainda não foram extraídos para pacotes compartilhados nem validados contra outros módulos.
- **API `/v1` versionada, autenticação/RBAC, Controller, health checks de serviços, reconciliação cross-service e deploy completo**: pendentes de integração e gates de segurança. A API read-only do núcleo não é uma API de ordens.

Fluxo **alvo, não implementado**: `Tucatreder → API → Alfa Ômega → Zeus → QSX-AOS → Paper Execution → Event Store/Audit`. Nenhum frontend ou dashboard tem permissão direta para pular o Risk Governor. O modo live não faz parte do escopo atual.

## Rodar apenas a API de observabilidade local

```bash
docker compose up --build
curl http://127.0.0.1:8000/events/verify
curl http://127.0.0.1:8000/strategy/health
```

Esse compose expõe exclusivamente observabilidade em localhost, usa arquivo SQLite persistente em volume Docker, e **não** inicia PostgreSQL, dashboard ou execução paper automática. Não exponha a API read-only na internet sem controle de acesso, pois ela exibe eventos.

## Testes existentes do núcleo

```bash
cd modules/qsx-aos
python -m pip install -r requirements.txt
python -m pytest -q tests
python -m compileall -q core observability alpha research risk execution tests
```

## Próxima integração

1. Receber o código real do Tucatreder e, se existir, a implementação própria do Alfa-mega.
2. Definir contratos de API, identidade e trilha de autorização, preservando o Risk Governor soberano no Core.
3. Migrar dados do SQLite para PostgreSQL com teste de replay e recovery antes de trocar a fonte de verdade.
4. Implementar gates de integração, RBAC e testes de falha, só então disponibilizar um stack completo de deploy em paper.
