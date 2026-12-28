# Release-gate da branch `auditoria/01-concorrencia-rng` — EM ANDAMENTO

Iniciado em 03/12/2026, interrompido a pedido do responsável. **Sem parecer
ainda.** HEAD `071e7aa` (no GitHub), `main` em `c6767fc` (= merge-base).

| # | Item | Situação | Evidência |
|---|---|---|---|
| 1 | Branch e escopo | ok | 6 commits sem merge; 39 arquivos, `6566 insertions(+)`, nenhuma remoção. Só `.claude/`, `AUDITORIA/`, `backend/tests/auditoria/` e `.gitignore` (+`.claude/settings.local.json`). Nenhum arquivo de produção. |
| 2 | Suíte completa (Docker) | **pendente** | Foi iniciada e não chegou a terminar antes da parada. Rodar de novo (comando abaixo). Esperado: ~1032 passed, 7 xfailed. |
| 2b | Suíte com `pytest -n auto` | **pendente** | A `main` passou a usar xdist antes de cada merge (`docs/dados-reais/FOOTBALL-DATA-IMPLEMENTATION-PLAN.md`). Conferir que `tests/auditoria` (threads, fixtures de módulo) passa em paralelo, num container descartável com `pytest-xdist`. |
| 3 | Baseline de simulação | não se aplica | motor não mudou |
| 4 | Migração | não se aplica | `schema.sql`/`conexao.py` não mudaram |
| 5 | Diagnóstico de integridade | coberto pela suíte | `test_base_limpa_nao_tem_achado_forte` (base limpa gerada pelos fluxos do jogo) |
| 6 | Revisão independente | ressalva | 4 rodadas de `/code-review`; os 10 achados da 4ª foram corrigidos, mas o código novo do `guarda.py` (~280 linhas) ainda não passou por revisão independente |
| 7 | Segurança | ok | busca por chaves/tokens/senhas no diff sem achados reais; nenhum `.env`, `.db`, backup ou chave entre os arquivos |
| 8 | Frontend | não se aplica | nenhum arquivo de `frontend/` no diff |
| 9 | Reversão | ok | sem efeito em produção: a imagem copia só `backend/` e `frontend/`, e o `.dockerignore` exclui `backend/tests`. Reverter = `git revert -m 1 <merge>`. Não há CI. |
| 10 | Backup | pendente | responsável confirma antes do merge (o merge reconstrói e reinicia o container na VPS, mesmo sem mudar o conteúdo da imagem) |

## Para retomar

```bash
docker run --rm -v "$PWD":/repo:ro -e PYTHONDONTWRITEBYTECODE=1 -w /repo/backend \
  taldo-auditoria:py312 python -m pytest -p no:cacheprovider tests -q -W ignore -rxX
```

Depois: o item 2b, a decisão sobre os scripts de reprodução de R1/R2 e o parecer.
