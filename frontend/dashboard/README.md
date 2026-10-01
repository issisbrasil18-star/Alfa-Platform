# Alfa-Platform Dashboard

Interface web do pipeline paper. Substitui o frontend "Tucatreder"
planejado originalmente, cujo código-fonte nunca foi fornecido.

- Lê saúde, estado, posições, eventos e auditoria da API `/v1`
- Dispara ciclos paper (`POST /v1/paper/run`)
- Badge **PAPER ONLY — live trading disabled** em todas as páginas
- Nunca fala com exchanges; não há modo live nesta release

## Rodar

```bash
pip install -r requirements.txt
BACKEND_URL=http://127.0.0.1:8000 python app.py   # porta 5000
```

Variáveis: `BACKEND_URL` (backend API), `FLASK_SECRET_KEY` (sessões),
`DASHBOARD_HOST`/`DASHBOARD_PORT` (default 0.0.0.0:5000).
