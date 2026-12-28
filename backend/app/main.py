"""Ponto de entrada da API (FastAPI).

Uso (a partir da pasta backend/):
    uvicorn app.main:app --reload

Jogo:              http://localhost:8000
Docs interativas:  http://localhost:8000/docs
"""

import logging
from contextlib import asynccontextmanager
import re

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.contas import exigir_dono
from app.api.exibicao import ExibicaoMiddleware
from app.api.contas import router as contas_router
from app.api.routes import router
from app.core.config import FRONTEND_DIR
from app.db.conexao import conectar, init_db
from scripts import mundos

log = logging.getLogger("taldo")


class FrontendSempreAtual(StaticFiles):
    """Arquivos do frontend com `Cache-Control: no-cache`: o navegador
    guarda, mas pergunta ao servidor (ETag) se mudou antes de reusar.
    Sem isso ele reaproveita um módulo JS velho depois de uma atualização."""

    async def get_response(self, path, scope):
        resposta = await super().get_response(path, scope)
        resposta.headers["Cache-Control"] = "no-cache"
        return resposta


def conferir_mundos():
    """Os mundos (v2.7) que algum save usa e não estão íntegros no disco —
    o save não abriria. Só avisa no log: o resto do jogo segue."""
    conn = conectar()
    try:
        usados = {r[0] for r in conn.execute("SELECT DISTINCT mundo FROM simulacao")}
    finally:
        conn.close()
    ruins = {}
    for mundo in sorted(usados | {mundos.MUNDO_PADRAO}):
        try:
            mundos.verificar(mundo)
        except mundos.MundoIndisponivel as e:
            ruins[mundo] = str(e)
            log.error("Mundo indisponível: %s", e)
    return ruins


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    conferir_mundos()
    yield


app = FastAPI(
    title="Taldo Manager API",
    description="API para simular temporadas e navegar nos resultados.",
    version="1.0.0",
    lifespan=lifespan,
)


# nomes de exibição no lugar das chaves "apif:<id>" (v2.7); o v1 passa igual
app.add_middleware(ExibicaoMiddleware)


@app.exception_handler(mundos.MundoIndisponivel)
async def mundo_indisponivel(request: Request, exc: mundos.MundoIndisponivel):
    """Save cujo mundo (v2.7) sumiu ou foi alterado: erro claro, nunca um
    500 genérico — e nunca carregar outro mundo no lugar."""
    return JSONResponse(status_code=503, content={"detail": str(exc)})


app.include_router(contas_router)
# toda rota do jogo pede login e confere o dono do save (v2.1)
app.include_router(router, dependencies=[Depends(exigir_dono)])


@app.middleware("http")
async def proteger_modo_carreira_jogador(request, call_next):
    """No modo atleta, só rotina e avanço da simulação podem ser alterados."""
    if request.method in {"POST", "PATCH", "PUT", "DELETE"}:
        match = re.match(r"^/simulacoes/([^/]+)(?:/|$)", request.url.path)
        if match and not re.fullmatch(r"[0-9]+", match.group(1)):
            # o FastAPI leria "1.0" ou "+1" como 1, por fora deste bloqueio
            return JSONResponse(status_code=404, content={"detail": "Não encontrado"})
        if match:
            path = request.url.path
            allowed = (
                (request.method == "DELETE" and re.fullmatch(r"/simulacoes/\d+", path))
                or re.fullmatch(r"/simulacoes/\d+/rodadas", path)
                or re.fullmatch(r"/simulacoes/\d+/calendario/(?:dia|continuar)", path)
                or re.fullmatch(r"/simulacoes/\d+/carreira-jogador/treino", path)
                or re.fullmatch(r"/simulacoes/\d+/carreira-jogador/rotina(?:/\d+)?", path)
                or re.fullmatch(r"/simulacoes/\d+/carreira-jogador/(?:pedidos|(?:propostas|entrevista)/\d+)", path)
                or re.fullmatch(r"/simulacoes/\d+/carreira-jogador/proxima-temporada", path)
            )
            conn = conectar()
            try:
                row = conn.execute(
                    "SELECT modo_jogo FROM simulacao WHERE id = ?", (int(match.group(1)),)
                ).fetchone()
            finally:
                conn.close()
            if row and row["modo_jogo"] == "jogador" and not allowed:
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Decisões administrativas não fazem parte da carreira do atleta"},
                )
    return await call_next(request)

# O frontend é servido pela própria API: mesmo endereço, então não
# precisa de CORS. Montado por último, as rotas da API têm prioridade;
# o resto ("/", "/js/...", "/style.css") cai nos arquivos de frontend/.
if FRONTEND_DIR.is_dir():
    app.mount("/", FrontendSempreAtual(directory=FRONTEND_DIR, html=True), name="frontend")
