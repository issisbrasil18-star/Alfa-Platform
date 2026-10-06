"""P0-10 — auditoria como rotina: falha detectada e ALERTADA."""
import json
import sqlite3

import pytest

from core.event_store.event_store import EventStore, EventStoreError
from observability.audit_check import AuditCheck, AuditCheckError


def _seed(store):
    store.append("PAPER_SIGNAL", {"action": "buy", "confidence": 0.9},
                correlation_id="c1")
    store.append("PAPER_FILL", {"side": "buy", "qty": 1.0, "price": 100.0,
                                "instrument": "BTCUSDT"},
                correlation_id="c1")
    store.append("PAPER_SIGNAL", {"action": "sell", "qty": 1.0,
                                  "price": 104.0, "exit_reason": "STOP_LOSS"},
                correlation_id="c1")


def test_healthy_store_passes(tmp_path):
    store = EventStore(str(tmp_path / "a.db"))
    _seed(store)
    report = AuditCheck(store).run()
    assert report["verdict"] == "PASS"
    assert report["chain_ok"] is True
    assert report["findings"] == []
    assert report["events_audited"] == 3
    # PASS não emite alerta
    assert not [e for e in store.events if e["type"] == "AUDIT_ALERT"]


def test_lineage_missing_is_finding_and_alerted(tmp_path):
    store = EventStore(str(tmp_path / "a.db"))
    store.append("PAPER_SIGNAL", {"action": "buy"})  # sem correlation_id
    report = AuditCheck(store).run()
    assert report["verdict"] == "FAIL"
    codes = [f["code"] for f in report["findings"]]
    assert "LINEAGE_MISSING" in codes
    # o alerta foi EMITIDO no próprio store (rotina, não só endpoint)
    alerts = [e for e in store.events if e["type"] == "AUDIT_ALERT"]
    assert len(alerts) == 1
    assert alerts[0]["payload"]["findings"]


def test_exit_without_reason_is_finding(tmp_path):
    store = EventStore(str(tmp_path / "a.db"))
    store.append("PAPER_SIGNAL", {"action": "sell", "qty": 1},
                 correlation_id="c1")
    report = AuditCheck(store).run()
    codes = [f["code"] for f in report["findings"]]
    assert "EXIT_REASON_MISSING" in codes
    assert report["verdict"] == "FAIL"


def test_incomplete_fill_is_finding(tmp_path):
    store = EventStore(str(tmp_path / "a.db"))
    store.append("PAPER_FILL", {"side": "buy"}, correlation_id="c1")
    report = AuditCheck(store).run()
    codes = [f["code"] for f in report["findings"]]
    assert "FILL_INCOMPLETE" in codes


def test_chain_tamper_detected_in_same_cycle(tmp_path):
    """P0-10 PASS: falha de cadeia detectada em <1 ciclo e alertada."""
    db = str(tmp_path / "t.db")
    store = EventStore(db)
    _seed(store)
    # adulteração direta no SQLite (fora do EventStore)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE events SET payload = ? WHERE rowid = 1",
                 (json.dumps({"tampered": True}),))
    conn.commit()
    conn.close()
    # reabrir após a adulteração: DETECÇÃO na carga (< 1 ciclo),
    # fail-closed — o sistema se recusa a operar sobre store corrompido
    with pytest.raises(EventStoreError, match="corrupção"):
        EventStore(db)
