# QSX-AOS RC 0.7 — Research Engine

## Scope
RC 0.7 turns the Research Fabric into an executable, auditable validation pipeline. It remains strictly `RESEARCH_ONLY` and has no exchange-order dependency.

## Chain
Dataset Manifest → Research Run → Backtest → Walk-Forward/OOS → Leakage Gate → Cost/Slippage → Monte Carlo → Stress by Regime → Adversarial Parameter Sensitivity → Validation Gate → Research Passport → Champion/Challenger.

## Governance changes
- `AlphaRegistry` no longer promotes a signal from adversarial support alone.
- `PAPER_ACTIVE` requires a `ResearchPassport` with `validation_status=VALIDATED`.
- Unvalidated/rejected research cannot create paper orders through the gated path.
- Champion/Challenger accepts only validated passports.
- `/research/run` emits an auditable event chain and never emits order/fill events.
- Live trading remains hard-disabled.

## Reproducibility
- Dataset manifests are content-hashed.
- Research run identifiers are deterministic for the same dataset/model/indicator contract.
- Research passports have deterministic identity from the run contract and validation result.

## Important limitation
The baseline backtest is a deterministic research harness, not a production exchange simulator. It does not fit ML models and does not claim predictive validity. Real historical data, model fitting, robust walk-forward training, persistent event storage, and broker-grade execution remain later stages.
