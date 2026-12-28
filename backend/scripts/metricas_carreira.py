"""Métricas da Carreira de Jogador para calibrar o equilíbrio.

Fora do jogo: só lê o save e guarda fotos num JSONL ao lado do banco. Em
produção nada disto roda.

    python -m scripts.metricas_carreira servir    --db ~/taldo-teste/carreira.db
    python -m scripts.metricas_carreira relatorio --db ~/taldo-teste/carreira.db

`servir` abre o jogo normal em 127.0.0.1 e tira uma foto do atleta sempre que
a tela dele muda. `relatorio` resume cada temporada.
"""

import argparse
import json
import os
import re
import sqlite3
import statistics
import sys
from pathlib import Path


def _ler(caminho):
    conn = sqlite3.connect(f"file:{caminho}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _arquivo(caminho):
    return Path(f"{caminho}.metricas.jsonl")


# ---------------------------------------------------------------------------
# a foto: o que muda dia a dia e o save não guarda
# ---------------------------------------------------------------------------

def foto(conn, simulacao_id):
    """O atleta agora; None se o save não é de carreira ou já terminou."""
    sim = conn.execute("SELECT * FROM simulacao WHERE id = ?", (simulacao_id,)).fetchone()
    if sim is None or sim["modo_jogo"] != "jogador" or not sim["estado_json"]:
        return None
    from app.domain import atributos
    blob = json.loads(sim["estado_json"])
    carreira = sim["carreira_jogador_id"]
    elencos = [(nome, c["jogadores"]) for nome, c in blob["clubes"].items()]
    achado = next((
        (clube, nome, j) for clube, elenco in [*elencos, (None, blob["livres"])]
        for nome, j in elenco.items() if j.get("carreira_jogador_id") == carreira
    ), None)
    if achado is None:
        return None
    clube, nome, j = achado
    carteira = conn.execute(
        "SELECT saldo FROM carteira_jogador WHERE carreira_jogador_id = ?", (carreira,)
    ).fetchone()
    return {
        "carreira": carreira, "simulacao": simulacao_id, "temporada": sim["temporada"],
        "rodada": sim["rodada_atual"], "data": sim["data_atual"],
        "copa": bool(sim["copa_pendente"]), "clube": clube,
        "emprestado_por": (j["emprestimo"] or {}).get("de"),
        "energia": round(j["energia"]), "condicao": j["condicao"],
        "bem_estar": j["bem_estar"], "lesao": j["rodadas_lesao"],
        "overall": j["overall"], "potencial": j["potencial"], "fama": round(j["fama"]),
        "atributos": atributos.calcular(
            nome, j["posicao"], j["funcao"], j["overall"], j["atributos_bonus"]),
        "salario": j["salario"] if clube else 0, "contrato_anos": j["contrato_anos"],
        "saldo": carteira["saldo"] if carteira else 0,
    }


def anotar(caminho_db, simulacao_id, ultimas):
    """Guarda a foto se algo mudou desde a última deste save."""
    conn = _ler(caminho_db)
    try:
        nova = foto(conn, simulacao_id)
    finally:
        conn.close()
    if nova is None or ultimas.get(simulacao_id) == nova:
        return
    ultimas[simulacao_id] = nova
    with open(_arquivo(caminho_db), "a", encoding="utf-8") as saida:
        saida.write(json.dumps(nova, ensure_ascii=False) + "\n")


def servir(caminho_db, porta):
    os.environ["TALDO_DB"] = str(caminho_db)
    import uvicorn
    from starlette.concurrency import run_in_threadpool

    from app.main import app
    ultimas = {}

    @app.middleware("http")
    async def observar(request, call_next):
        resposta = await call_next(request)
        achado = re.match(r"^/simulacoes/([0-9]+)/", request.url.path)
        if achado and resposta.status_code < 300:
            try:
                await run_in_threadpool(anotar, caminho_db, int(achado.group(1)), ultimas)
            except Exception as exc:   # medir nunca atrapalha o jogo
                print(f"[métricas] {exc!r}", file=sys.stderr)
        return resposta

    uvicorn.run(app, host="127.0.0.1", port=porta)


# ---------------------------------------------------------------------------
# o relatório
# ---------------------------------------------------------------------------

def _fotos(caminho_db):
    arquivo = _arquivo(caminho_db)
    if not arquivo.exists():
        return []
    return [json.loads(linha) for linha in arquivo.read_text(encoding="utf-8").splitlines()]


def temporadas(caminho_db):
    """Um dict por temporada de cada carreira do banco."""
    from app.services.carreira_jogador_service import _jogos_de_copa
    conn, fotos, lista = _ler(caminho_db), _fotos(caminho_db), []
    try:
        for sim in conn.execute(
                "SELECT * FROM simulacao WHERE modo_jogo = 'jogador' "
                "ORDER BY carreira_jogador_id, temporada"):
            sid, cid = sim["id"], sim["carreira_jogador_id"]
            j = conn.execute(
                "SELECT j.*, c.nome AS clube FROM jogador j JOIN clube c ON c.id = j.clube_id "
                "WHERE j.simulacao_id = ? AND j.carreira_jogador_id = ?", (sid, cid)).fetchone()
            if j is None:
                continue
            liga = conn.execute(
                "SELECT COUNT(*) AS jogos, COALESCE(SUM(titular), 0) AS titular, "
                "COALESCE(SUM(COALESCE(saiu_min, 90) - COALESCE(entrou_min, 0)), 0) AS minutos, "
                "COALESCE(SUM(lesao_rodadas), 0) AS lesao "
                "FROM atuacao WHERE jogador_id = ?", (j["id"],)).fetchone()
            copas = [x for x in _jogos_de_copa(conn, cid)[1] if x["temporada"] == sim["temporada"]]
            dinheiro = {(r["tipo"], r["categoria"]): r["total"] for r in conn.execute(
                "SELECT tipo, categoria, SUM(valor) AS total FROM movimento_financeiro_jogador "
                "WHERE simulacao_id = ? GROUP BY tipo, categoria", (sid,))}
            agenda = {(r["atividade"], r["estado"]): r["n"] for r in conn.execute(
                "SELECT atividade, estado, COUNT(*) AS n FROM agenda_jogador "
                "WHERE simulacao_id = ? GROUP BY atividade, estado", (sid,))}
            propostas = {(r["tipo"], r["estado"]): r["n"] for r in conn.execute(
                "SELECT tipo, estado, COUNT(*) AS n FROM proposta_jogador "
                "WHERE simulacao_id = ? GROUP BY tipo, estado", (sid,))}
            minhas = [f for f in fotos if f["simulacao"] == sid]
            energia = [f["energia"] for f in minhas]
            lista.append({
                "carreira": cid, "temporada": sim["temporada"], "estado": sim["estado"],
                "clube": "sem clube" if j["livre"] else j["clube"], "idade": j["idade"],
                "overall": j["overall"], "potencial": j["potencial"],
                "atributos": [minhas[0]["atributos"], minhas[-1]["atributos"]] if minhas else None,
                "treinos": conn.execute(
                    "SELECT COUNT(*) FROM treino_jogador WHERE simulacao_id = ?",
                    (sid,)).fetchone()[0],
                "rodadas": sim["rodadas"], "jogos": liga["jogos"] + len(copas),
                "titular": liga["titular"] + sum(x["titular"] for x in copas),
                "minutos": liga["minutos"] + sum(x["minutos"] for x in copas),
                "gols": j["gols"], "nota": j["nota_media"], "lesao": liga["lesao"],
                "fama": j["fama"], "valor": j["valor_mercado"], "salario": j["salario"],
                "multa": j["multa_rescisoria"], "contrato_anos": j["contrato_anos"],
                "entradas": {k[1]: v for k, v in dinheiro.items() if k[0] == "entrada"},
                "despesas": {k[1]: v for k, v in dinheiro.items() if k[0] == "despesa"},
                "saldo": conn.execute(
                    "SELECT COALESCE(SUM(CASE m.tipo WHEN 'entrada' THEN m.valor ELSE -m.valor END), 0) "
                    "FROM movimento_financeiro_jogador m JOIN simulacao s ON s.id = m.simulacao_id "
                    "WHERE m.carreira_jogador_id = ? AND s.temporada <= ?",
                    (cid, sim["temporada"])).fetchone()[0],
                "agenda": {" ".join(k): v for k, v in agenda.items()},
                "propostas": {" ".join(k): v for k, v in propostas.items()},
                "emprestimos": conn.execute(
                    "SELECT COUNT(*) FROM emprestimo WHERE jogador_id = ?", (j["id"],)).fetchone()[0],
                "rodadas_sem_clube": len({f["rodada"] for f in minhas if f["clube"] is None}),
                "energia": ([min(energia), round(statistics.mean(energia)), max(energia)]
                            if energia else None),
                "fotos_abaixo_de_60": sum(e <= 60 for e in energia),
                "bem_estar": ([min(f["bem_estar"] for f in minhas),
                               round(statistics.mean(f["bem_estar"] for f in minhas)),
                               max(f["bem_estar"] for f in minhas)] if minhas else None),
                "fotos": len(minhas),
            })
    finally:
        conn.close()
    return lista


def imprimir(lista):
    for t in lista:
        print(f"\n== carreira {t['carreira']} · temporada {t['temporada']} ({t['estado']}) · "
              f"{t['clube']} · {t['idade']} anos")
        for chave, valor in t.items():
            if chave not in ("carreira", "temporada", "estado", "clube", "idade"):
                print(f"  {chave:20} {json.dumps(valor, ensure_ascii=False)}")


def main():
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("acao", choices=("servir", "relatorio"))
    args.add_argument("--db", required=True, type=lambda p: Path(p).expanduser().resolve())
    args.add_argument("--porta", type=int, default=8010)
    a = args.parse_args()
    if a.acao == "servir":
        servir(a.db, a.porta)
    else:
        imprimir(temporadas(a.db))


if __name__ == "__main__":
    main()
