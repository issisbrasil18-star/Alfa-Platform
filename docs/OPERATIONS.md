# Runbook de operação — Alfa-Platform

Ordem recomendada de uso, do seguro para o sensível. Tudo parte da raiz
do repositório. Modo paper não exige chaves nem ativação.

## 1. Subir o app paper

```bash
docker compose up --build          # api :8000, dashboard :5000 (localhost)
# ou sem Docker:
uvicorn backend.api.app:app --port 8000
cd frontend/dashboard && python app.py
```

## 1b. Deixar rodando 24/7 (o relógio dos 90 dias)

**Com Docker (recomendado)** — o serviço `cycler` já está no compose:

```bash
MARKET_DATA_SOURCE=coinbase docker compose up -d api dashboard cycler
docker compose logs -f cycler            # vê os ciclos
docker compose exec cycler tail -f /data/track_record.jsonl
```

**Sem Docker** — exemplo systemd em `scripts/systemd/alfa-paper-cycler.service`
(instalação comentada no próprio arquivo).

## 2. Construir o track record (Gate 1)

```bash
# alternativa manual (o serviço cycler já faz isso sozinho)
python3 scripts/paper_cycler.py --interval 300 --api http://127.0.0.1:8000

# relatório honesto do track record (exit 1 = Gate 1 pendente)
cd modules/qsx-aos && python3 -m observability.track_record \
    ../../alfa_events.db '{"BTCUSDT": <preco_atual>}' ../../track_report.json
```

O alpha fecha round-trips: com posição aberta, cada ciclo avalia saídas
determinísticas (stop-loss 2% > take-profit 4% > quebra de tendência) e a
venda fecha a posição inteira (regra `hold` quando nenhuma sai). Pendência
do Gate 1: 90 dias de operação contínua com métricas positivas.

## 3. Verificar a testnet (Gate 2)

```bash
python3 scripts/testnet_check.py            # ping + drift de relógio
ALFA_LIVE_API_KEY=... ALFA_LIVE_API_SECRET=... \
    python3 scripts/testnet_check.py --account   # valida assinatura
```

> **Atenção (BR):** os DADOS de mercado vêm de api.binance.com, que
> também responde 451 no Brasil. Use `MARKET_DATA_SOURCE=coinbase` — o
> Coinbase Exchange (api.exchange.coinbase.com) atende normalmente e já
> está integrado com o mesmo contrato (só candle fechado, fail-closed).

**451 = bloqueio geográfico** (Binance no Brasil): rode na máquina de
operação ou troque o conector por corretora acessível.

## 4. Ativar o modo live (Gate 9 — ato humano explícito)

```bash
PYTHONPATH=modules/qsx-aos python3 scripts/activate_live.py \
    --by "seu nome" --exchange binance_spot_testnet \
    --max-order-notional 250 --max-global-notional 1000   # em BRL
```

O script escreve um RASCUNHO auditável de `live_state/live_activation.json`.
A ativação só vale com: arquivo revisado + `ALFA_LIVE_ENABLED=1` no
ambiente + chaves via vault/ambiente (`ALFA_LIVE_API_KEY/SECRET`).

## 5. Parar tudo (Gate 4)

```bash
PYTHONPATH=modules/qsx-aos python3 scripts/kill_switch.py status
PYTHONPATH=modules/qsx-aos python3 scripts/kill_switch.py engage "motivo"
PYTHONPATH=modules/qsx-aos python3 scripts/kill_switch.py release --yes
```

Kill switch engajado bloqueia toda ordem live. Arquivo de halt ausente
do campo `engaged` ou ilegível = HALTED (fail-closed).

## Regras de segurança

- Chaves NUNCA em commit, repo ou `.env` versionado — só vault/ambiente.
- Chave de API sem permissão de saque; spot only; sem margem/futuros.
- Conta real exige TODOS os gates de `LIVE_READINESS.md` aprovados,
  começando por testnet e micro-capital.
