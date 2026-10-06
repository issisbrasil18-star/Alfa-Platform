"""P0-12 — gerador de evidência: PASS calculado, nunca declarado."""
import importlib.util
import json
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..",
                                    "..", ".."))
SCRIPT = os.path.join(ROOT, "scripts", "gate_evidence.py")


@pytest.fixture(scope="module")
def ge():
    spec = importlib.util.spec_from_file_location("gate_evidence", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["gate_evidence"] = mod
    spec.loader.exec_module(mod)
    return mod


CONTRACT = ("gate", "name", "generated_at", "generator", "verdict",
            "inputs", "checks")


def test_artifact_contract_all_fields(ge):
    art = ge.run_gate("G4", {"store": "x"})
    for key in CONTRACT:
        assert key in art, f"campo faltando no artefato: {key}"
    assert art["verdict"] == "PASS"
    assert isinstance(art["checks"], list) and art["checks"]
    for c in art["checks"]:
        assert set(c) == {"name", "expected", "actual", "pass"}


def test_offline_gates_compute_pass(ge):
    for gid in ("G3", "G4", "G5", "G6", "G8", "G9", "G10"):
        art = ge.run_gate(gid, {"store": "nonexistent.db"})
        assert art["verdict"] == "PASS", (
            f"{gid} deveria computar PASS offline: "
            f"{[c for c in art['checks'] if not c['pass']]}")


def test_g1_without_90_days_honestly_fails(ge):
    """Sem track record real, G1 é FAIL — o veredito não mente."""
    art = ge.run_gate("G1", {"store": "nonexistent.db"})
    assert art["verdict"] == "FAIL"
    assert any(not c["pass"] for c in art["checks"])


def test_g2_without_demo_keys_honestly_fails(ge):
    """Sem chaves demo do owner, G2 é FAIL — nada de PASS por esperança."""
    art = ge.run_gate("G2", {"store": "x"})
    assert art["verdict"] == "FAIL"
    names = [c["name"] for c in art["checks"] if not c["pass"]]
    assert any("demo" in n for n in names)


def test_verdict_never_passes_with_failed_check(ge):
    art = ge.run_gate("G1", {"store": "nonexistent.db"})
    assert art["verdict"] == "FAIL" and not ge._checks_pass(art["checks"])
