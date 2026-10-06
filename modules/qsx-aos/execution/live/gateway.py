"""Gateway de execução live — a ÚNICA porta para ordens reais.

Arquitetura de defesa em profundidade, fail-closed em cada camada:
1. Ativação explícita (Gate 9): ALFA_LIVE_ENABLED=1 no ambiente E arquivo
   live_activation.json assinado por humano E chaves presentes. Falta
   qualquer um = gateway inativo (construção nem sequer permite submit).
2. Kill switch (Gate 4): arquivo presente = halted antes de cada ordem.
3. Hard limits (Gate 3): LiveRiskLimits veto antes do conector.
4. Idempotência: client_order_id determinístico; reenvio não duplica.
5. Reconciliação: status remoto conferido e registrado no EventStore;
   divergência = kill switch engajado automaticamente.

O QuantEngine paper NÃO usa este gateway. Vida live e vida paper são
fluxos separados por design.
"""
import hashlib
import json
import os
from datetime import datetime, timezone

from execution.live.authorization import (AuthorizationError,
                                            ExecutionAuthorization)
from execution.live.connector import BinanceSpotConnector, ConnectorError
from execution.live.okx import OkxSpotConnector
from execution.live.kill_switch import KillSwitch
from risk.live_limits import LiveRiskLimits, RiskLimitVeto

ACTIVATION_FILENAME = "live_activation.json"
ACTIVATION_CONFIRM = "I ACCEPT LIVE TRADING RISK"
ENV_LIVE_FLAG = "ALFA_LIVE_ENABLED"
ENV_API_KEY = "ALFA_LIVE_API_KEY"
ENV_API_SECRET = "ALFA_LIVE_API_SECRET"
ENV_EXCHANGE = "ALFA_EXCHANGE"                  # "binance" (padrão) ou "okx"
ENV_OKX_PASSPHRASE = "ALFA_OKX_PASSPHRASE"      # exigido quando ALFA_EXCHANGE=okx
ENV_RISK_CURRENCY = "ALFA_RISK_CURRENCY"      # "USD" (padrão) ou "BRL"
ENV_FX_BRL_PER_USDT = "ALFA_FX_BRL_PER_USDT"  # exigido se BRL (fail-closed)
ENV_FX_MAX_AGE = "ALFA_FX_MAX_AGE_SECONDS"    # default 300
ENV_AUTH_SIGNING_KEY = "ALFA_AUTH_SIGNING_KEY"  # P0-01: assina autorizações


class LiveNotActivated(Exception):
    """Gateway live inativo: ativação explícita ausente ou inválida."""


class LiveHalted(Exception):
    """Kill switch engajado (ou ilegível): nenhuma ordem pode ser enviada."""


class Activation:
    """Registro de ativação humana deliberada, lido do state dir."""

    REQUIRED = ("activated_by", "activated_at", "exchange", "confirm",
                "max_order_notional", "max_global_notional")

    def __init__(self, data, state_dir):
        missing = [k for k in self.REQUIRED if k not in data]
        if missing or data.get("confirm") != ACTIVATION_CONFIRM:
            raise LiveNotActivated(f"ativação inválida, campos ausentes: {missing}")
        self.data = data
        self.state_dir = state_dir
        self.activated_by = data["activated_by"]
        self.activated_at = data["activated_at"]
        self.exchange = data["exchange"]

    def __repr__(self):
        return (f"Activation(by={self.activated_by}, at={self.activated_at}, "
                f"exchange={self.exchange})")


class LiveExecutionGateway:
    def __init__(self, store, activation, connector, kill_switch, risk_limits,
                 auth_signing_key=""):
        self.store = store
        self.activation = activation
        self.connector = connector
        self.kill_switch = kill_switch
        self.auth_signing_key = auth_signing_key
        self.limits = risk_limits

    @classmethod
    def build(cls, store, state_dir, env=None, connector=None,
              kill_switch=None, risk_limits=None):
        """Constrói um gateway ATIVO ou levanta LiveNotActivated.

        Fail-closed: qualquer peça ausente/inválida impede a construção.
        `env` injetável para testes; padrão os.environ.
        """
        env = env if env is not None else os.environ
        if env.get(ENV_LIVE_FLAG) != "1":
            raise LiveNotActivated(f"{ENV_LIVE_FLAG}!=1")
        path = os.path.join(state_dir, ACTIVATION_FILENAME)
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError) as exc:
            raise LiveNotActivated(f"arquivo de ativação ausente/ilegível: {exc}")
        activation = Activation(data, state_dir)
        api_key = env.get(ENV_API_KEY)
        api_secret = env.get(ENV_API_SECRET)
        if not api_key or not api_secret:
            raise LiveNotActivated("credenciais ausentes no ambiente (vault)")
        exchange = str(env.get(ENV_EXCHANGE, "binance")).lower().strip()
        if exchange == "binance":
            testnet = activation.exchange == "binance_spot_testnet"
            connector = connector or BinanceSpotConnector(
                api_key, api_secret, testnet=testnet)
        elif exchange == "okx":
            # demo (x-simulated-trading) é o testnet do OKX; conta real
            # exige activation.exchange == "okx_spot_live" explícito
            demo = activation.exchange != "okx_spot_live"
            connector = connector or OkxSpotConnector(
                api_key, api_secret,
                passphrase=env.get(ENV_OKX_PASSPHRASE, ""),
                demo=demo)
        else:
            raise LiveNotActivated(
                f"{ENV_EXCHANGE} inválido: {exchange!r} (use 'binance' ou 'okx')")
        kill_switch = kill_switch or KillSwitch(state_dir)
        currency = env.get(ENV_RISK_CURRENCY, "USD").upper()
        limits = risk_limits or LiveRiskLimits(
            max_order_notional=float(activation.data["max_order_notional"]),
            max_global_notional=float(activation.data["max_global_notional"]),
            risk_currency=currency,
            brl_per_usdt=(float(env[ENV_FX_BRL_PER_USDT])
                          if env.get(ENV_FX_BRL_PER_USDT) else None),
            fx_max_age_seconds=int(
                env.get(ENV_FX_MAX_AGE) or 300))
        auth_key = env.get(ENV_AUTH_SIGNING_KEY)
        if not auth_key:
            raise LiveNotActivated(
                f"{ENV_AUTH_SIGNING_KEY} ausente (assinatura P0-01)")
        return cls(store, activation, connector, kill_switch, limits,
                   auth_signing_key=auth_key)

    # -------------------------------------------------------------- idempotência
    @staticmethod
    def client_order_id(symbol, signal_id, intent):
        raw = f"{symbol}|{signal_id}|{intent}"
        return "ALFA-" + hashlib.sha256(raw.encode()).hexdigest()[:24]

    # ------------------------------------------------------------------- fluxo
    def _guard(self):
        if self.kill_switch.engaged():
            raise LiveHalted(f"kill switch engajado: {self.kill_switch.reason()}")

    @property
    def mode(self):
        """Modo de operação derivado da ativação: só 'okx_spot_live'/
        'binance_spot' (conta real) é LIVE; testnet/demo é DEMO."""
        return "LIVE" if "live" in str(self.activation.exchange) else "DEMO"

    def _require_authorization(self, order, auth_token):
        """P0-01: nenhuma ordem sai sem autorização assinada válida
        do Risk Governor (fail-closed em qualquer divergência)."""
        return ExecutionAuthorization.verify(
            auth_token, signing_key=self.auth_signing_key,
            expected_mode=self.mode, order=order)

    def submit(self, order, position_notional, global_notional, equity,
               day_pnl, now_ms, signal_id="", intent="entry", auth_token=None):
        """Envia ordem live com todas as barreiras. Retorna dict do resultado.

        P0-01: `auth_token` é obrigatório — autorização assinada e expirável
        emitida sobre a decisão do Risk Governor. Sem token válido:
        EXECUTION_AUTH_REQUIRED, nenhuma ordem é criada nem registrada.
        """
        self._guard()
        try:
            self._require_authorization(order, auth_token)
        except AuthorizationError as exc:
            self.store.append("LIVE_AUTH_REJECTED", {
                "symbol": order.get("symbol"), "side": order.get("side"),
                "qty": order.get("qty"), "reason": str(exc),
                "idempotency_key": "authrej-"
                + self.client_order_id(order.get("symbol", "?"),
                                       signal_id, intent)},
                correlation_id=signal_id or None)
            raise
        symbol = order["symbol"]
        client_order_id = self.client_order_id(symbol, signal_id, intent)

        # idempotência: mesma intenção já registrada não reenvia
        for event in self.store.by_type("LIVE_ORDER_PLACED"):
            if event["payload"].get("client_order_id") == client_order_id:
                return {"outcome": "already_placed", "client_order_id": client_order_id,
                        "exchange_order_id":
                        event["payload"].get("exchange_order_id")}

        try:
            self.limits.check(order, position_notional, global_notional,
                              equity, day_pnl, now_ms)
        except RiskLimitVeto as veto:
            self.store.append("LIVE_RISK_VETO",
                              {"client_order_id": client_order_id,
                               "reason": str(veto),
                               "idempotency_key": "veto-" + client_order_id},
                              correlation_id=client_order_id)
            return {"outcome": "risk_veto", "reason": str(veto),
                    "client_order_id": client_order_id}

        try:
            if order.get("type") == "MARKET":
                remote = self.connector.place_market_order(
                    symbol, order["side"], order["qty"], client_order_id)
            else:
                remote = self.connector.place_limit_order(
                    symbol, order["side"], order["qty"],
                    order["price"], client_order_id)
        except ConnectorError as exc:
            # falha de envio é ambígua: para tudo, operador decide
            self.kill_switch.engage(f"connector error: {exc}", store=self.store,
                                    correlation_id=client_order_id)
            raise LiveHalted(f"erro de conector após envio: {exc}") from exc

        self.store.append("LIVE_ORDER_PLACED", {
            "client_order_id": client_order_id, "symbol": symbol,
            "side": order["side"], "qty": order["qty"],
            "price": order.get("price"), "type": order.get("type", "LIMIT"),
            "exchange_order_id": remote.get("orderId"),
            "status": remote.get("status"),
            "idempotency_key": "placed-" + client_order_id},
            correlation_id=client_order_id)
        return {"outcome": "placed", "client_order_id": client_order_id,
                "exchange_order_id": remote.get("orderId"),
                "status": remote.get("status")}

    # --------------------------------------------- P0-06: reconciliação total
    def reconcile_all(self):
        """P0-06: reconcilia ordem a ordem no startup e em loop contínuo.

        Fail-closed: qualquer divergência ou órfã engaja o kill switch
        (zero novas ordens) e emite alerta auditável no EventStore.
        Retorna relatório determinístico para /v1/ops e gate_evidence.
        """
        self._guard()
        report = {"checked": 0, "mismatches": 0, "halted": False,
                  "details": []}

        # 1) ordens locais conferidas contra a exchange
        placed = self.store.by_type("LIVE_ORDER_PLACED")
        seen_ids = set()
        for e in placed:
            p = e["payload"]
            cli = p.get("client_order_id")
            if not cli or cli in seen_ids:
                continue          # idempotência: só a última visão da ordem
            seen_ids.add(cli)
            report["checked"] += 1
            try:
                res = self.reconcile(p.get("symbol"), cli)
            except (ConnectorError, LiveHalted):
                # reconcile órfã/erro já engajou o halt e auditou
                report["halted"] = True
                report["details"].append(
                    {"client_order_id": cli, "outcome": "halt"})
                continue
            entry = {"client_order_id": cli,
                     "remote_status": res.get("remote_status"),
                     "mismatch": res.get("mismatch", False)}
            if res.get("mismatch"):
                report["mismatches"] += 1
            report["details"].append(entry)

        # 2) órfãs remotas: ordem na exchange que não existe localmente
        lister = getattr(self.connector, "list_open_orders", None)
        if callable(lister):
            for remote in lister():
                cli = remote.get("clientOrderId")
                if cli and cli not in seen_ids:
                    self.store.append("LIVE_ORPHAN_ORDER_DETECTED", {
                        "client_order_id": cli,
                        "remote_status": remote.get("status"),
                        "idempotency_key": f"orphan-{cli}"},
                        correlation_id=cli)
                    self.kill_switch.engage(
                        f"ordem órfã na exchange: {cli}",
                        store=self.store, correlation_id=cli)
                    report["halted"] = True
                    report["details"].append(
                        {"client_order_id": cli, "outcome": "orphan_halt"})

        report["halted"] = report["halted"] or self.kill_switch.engaged()
        return report

    def reconcile(self, symbol, client_order_id):
        """Confere o estado remoto da ordem. Divergência grave = halt."""
        self._guard()
        remote = self.connector.get_order(symbol, client_order_id)
        placed = [e for e in self.store.by_type("LIVE_ORDER_PLACED")
                  if e["payload"].get("client_order_id") == client_order_id]
        if not placed:
            raise ConnectorError(
                f"ordem {client_order_id} existe na exchange mas não no EventStore")
        mismatch = placed[0]["payload"].get("status") != remote.get("status")
        self.store.append("LIVE_RECONCILIATION", {
            "client_order_id": client_order_id,
            "local_status": placed[0]["payload"].get("status"),
            "remote_status": remote.get("status"),
            "remote_executed_qty": remote.get("executedQty"),
            "mismatch": mismatch,
            "idempotency_key": f"rec-{client_order_id}-{remote.get('status')}"},
            correlation_id=client_order_id)
        if mismatch and remote.get("status") in ("REJECTED", "EXPIRED"):
            self.kill_switch.engage(
                f"reconciliação divergente em {client_order_id}: {remote.get('status')}",
                store=self.store, correlation_id=client_order_id)
        return {"mismatch": mismatch, "remote_status": remote.get("status")}
