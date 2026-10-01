"""Gate 4 — kill switch: engate, fail-closed e release auditado."""
import pytest

from core.event_store.event_store import EventStore
from execution.live.kill_switch import KillSwitch, RELEASE_CONFIRM


def test_disengaged_by_default(tmp_path):
    ks = KillSwitch(str(tmp_path))
    assert ks.engaged() is False


def test_engage_and_reason(tmp_path):
    ks = KillSwitch(str(tmp_path))
    ks.engage("stop diário atingido")
    assert ks.engaged() is True
    assert ks.reason() == "stop diário atingido"


def test_corrupt_file_is_halted_fail_closed(tmp_path):
    ks = KillSwitch(str(tmp_path))
    ks.engage("x")
    (tmp_path / "live_halt.json").write_text("{corrompido")
    assert ks.engaged() is True
    assert "ilegível" in ks.reason()


def test_missing_engaged_field_means_halted(tmp_path):
    ks = KillSwitch(str(tmp_path))
    (tmp_path / "live_halt.json").write_text('{"reason": "campo ausente"}')
    assert ks.engaged() is True


def test_release_requires_confirmation(tmp_path):
    ks = KillSwitch(str(tmp_path))
    ks.engage("manual")
    with pytest.raises(ValueError):
        ks.release("ok")
    ks.release(RELEASE_CONFIRM)
    assert ks.engaged() is False


def test_events_audited(tmp_path):
    ks = KillSwitch(str(tmp_path))
    store = EventStore(str(tmp_path / "e.db"))
    ks.engage("motivo", store=store, correlation_id="corr-1")
    ks.release(RELEASE_CONFIRM, store=store, correlation_id="corr-1")
    types = [e["type"] for e in store.events]
    assert "KILL_SWITCH_ENGAGED" in types and "KILL_SWITCH_RELEASED" in types
