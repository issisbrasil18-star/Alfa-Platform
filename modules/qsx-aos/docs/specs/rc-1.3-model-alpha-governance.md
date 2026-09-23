# QSX-AOS RC 1.3 — Model/Alpha Passport + Champion/Challenger

## Objetivo

Transformar a validação de pesquisa em um contrato de governança verificável. Um resultado `VALIDATED` isolado não autoriza um alpha. A promoção depende de um Alpha Passport completo, fingerprint íntegro e todos os gates obrigatórios.

## Gates

1. Reprodutibilidade — run/dataset/configuração identificáveis.
2. Walk-forward — leakage-free e janelas OOS presentes.
3. Out-of-sample — OOS acima do threshold configurado.
4. Monte Carlo — evidência disponível.
5. Stress — evidência por regime disponível.
6. Adversarial — teste de robustez aprovado.
7. Cost/Slippage — cenários de custo não invalidam a hipótese.
8. Capacity — medição explícita; ausência de medição falha fechado.
9. Stability — medição explícita; ausência de medição falha fechado.

## Champion/Challenger

- `RESEARCH`: evidência incompleta ou gate falho.
- `CHALLENGER`: todos os gates aprovados.
- `CHAMPION`: challenger aprovado que vence o gate de promoção.
- `DEGRADED`: alpha perde condições operacionais.
- `RETIRED`: removido por governança.
- `KILLED`: estado terminal futuro da camada de governance.

A promoção não usa somente PnL ou a melhor das 27 combinações. A comparação usa score determinístico ajustado a OOS, Sharpe, Profit Factor, drawdown e sensibilidade a custos.

## Segurança de governança

O sistema rejeita passports mínimos ou falsos que apenas declarem `validation_status=VALIDATED`. O `passport_fingerprint` cobre o conteúdo de evidência e é verificado antes da promoção.

`QuantEngine` continua sem cliente de exchange e sem rota LIVE. Apenas um Alpha Passport completo e aprovado pode resultar em `PAPER_ACTIVE`, e toda ordem paper continua passando pelo Risk Governor.

## Estado do RC 1.3

- Alpha Passport v2 implementado.
- Promotion gates implementados.
- Fingerprint/reprodutibilidade implementados.
- Champion/Challenger formalizado.
- Demotion/retirement implementados.
- Fake `VALIDATED` bloqueado.
- Capacity e Stability sem evidência passam a falhar fechado.
- 55 testes passando.
- `compileall` passando.

## Limitação deliberada

O RC 1.3 não inventa evidência de capacidade ou estabilidade. O `ResearchEngine` atual marca esses gates como pendentes/falhos até que a medição específica seja implementada. Isso impede promoção prematura e prepara o RC 1.4 Persistent Event Store + Replay + Recovery.
