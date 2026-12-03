# Auditoria 04 — correções do 4º code review

Data: 24/11 a 03/12/2026. Branch: `auditoria/01-concorrencia-rng`.

## Contexto

Antes do 4º code review entrou a regra `deny` nos arquivos de proteção
(commit `39398c2`): o Claude não consegue mais alterar `.claude/hooks/`,
`.claude/settings*.json`, `.claude/auditoria/`, `.claude/agents/` nem
`~/.claude/settings*.json`. Por isso as correções do `guarda.py` foram
desenvolvidas numa cópia e entregues como **patch para o responsável
aplicar**: `AUDITORIA/patches/04_guarda_code_review.patch`.

## Achados e o que foi feito

| # | Arquivo | Achado | Situação |
|---|---|---|---|
| 1 | `guarda.py` | `git checkout main`/`git switch` não pediam aprovação; a `main` não tem `.claude/`, então a troca apaga as proteções | patch: troca de branch → "ask"; só `checkout -b x`/`switch -c x` sem ponto de partida passam |
| 2 | `guarda.py` | texto depois de `\|` ou `&` simples após `git commit` era tratado como mensagem | patch: `\|`, `&`, `(`, `)` separam (`2>&1` e `&>` não) |
| 3 | `guarda.py` | `cd` dentro de subshell/pipeline mudava a pasta dos comandos de fora | patch: escopo por subshell (`( )`, `$( )`, crase, pipeline, `&`) |
| 4 | `guarda.py` | pasta acima do repositório não contava como pasta-mãe | patch |
| 5 | `guarda.py` | `env`, `time`, `command`, `nice`, `sudo`... escondiam o `rm` | patch: prefixos descartados; `bash -c '...'` analisado |
| 6 | `guarda.py` | mensagem que só cita `pytest TALDO_DB=<padrão>` recebia "deny" | patch: "deny" só no pytest reconhecido; a busca no texto vira "ask" |
| 7 | `guarda.py` | qualquer `guarda.py` era tratado como leitura | patch: só o arquivo do projeto |
| 8 | `guarda.py` | testes antes do commit rodavam sobre a pasta de trabalho | patch: cópia temporária (índice + o que o comando prepara), apagada no fim |
| 9 | `AUDITORIA/scripts/diagnostico_integridade.py` | `immutable=1` ignora `-wal`/`-journal`: relatório sem as transações recentes | **corrigido**: recusa cópia com `-wal`/`-journal` não vazio |
| 10 | `backend/tests/auditoria/test_auditoria_protecao_banco.py` | falhava com `TALDO_DB` exportado no shell/CI | **corrigido**: `delenv` depois do `undo()` |

Os achados 2 e 7 eram de comando montado de propósito; a recomendação
inicial era só documentá-los, mas a correção era pequena e entrou no patch.

## Testes (resultado literal)

- Testes novos contra o `guarda.py` ORIGINAL: `Ran 50 tests` / `FAILED (failures=8)`
  (um por achado 1–8).
- Com o patch: `Ran 50 tests in 19.362s` / `OK`.
- Patch aplicado numa cópia descartável do HEAD: arquivos com o mesmo
  SHA-256 da versão testada; `OK`.
- Achado 8 com o Docker real, no repositório real: cópia só do índice
  `35 passed, 7 xfailed`; com os 3 arquivos do bloco C como `git add`
  `38 passed, 7 xfailed`.
- Achados 9 e 10: testes novos vermelhos antes (`2 failed, 1 passed`;
  `1 failed, 3 passed` com `TALDO_DB=/tmp/x.db`), e depois
  `38 passed, 7 xfailed` com e sem `TALDO_DB` exportado.

## Como aplicar o patch (responsável)

```bash
git apply --check AUDITORIA/patches/04_guarda_code_review.patch
git apply AUDITORIA/patches/04_guarda_code_review.patch
python3 .claude/hooks/test_guarda.py      # esperado: Ran 50 tests ... OK
```

SHA-256 esperados depois de aplicar:

```
7d29bce871d57f635887ddbec3b7335f8e41218062803a5f1ae63aabb95665b1  .claude/hooks/guarda.py
dc80b4efb32faea0ea1e90370bcfbf7fd2744ed265f50d2d20bec7f130950181  .claude/hooks/test_guarda.py
f9f47697513f34f074091e7cb73fd7c2681e13f53855e0f2023dcb823bda0298  .claude/hooks/README.md
```

## Limitações

- Continua sendo análise de texto: variável definida em outro comando,
  `eval`, base64 e scripts em arquivo escapam (ver README dos hooks).
- O achado 1 só se resolve de vez quando `.claude/` chegar à `main`.
- `git checkout <arquivo>` (restaurar um arquivo) agora também pede aprovação.

## Código de produção

Nenhum arquivo de produção foi alterado (`backend/app/`, `frontend/`,
`backend/scripts/`, `backend/data/`, `deploy/`, `Dockerfile`,
`requirements.txt`).
