"""O coletor de métricas da carreira só lê o save e resume a temporada."""

from pathlib import Path

from app.core.config import caminho_banco
from app.db.conexao import conectar
from app.services import temporada_service
from scripts import metricas_carreira
from tests.services.test_carreira_jogador_service import _criar, _linhas


def test_foto_e_relatorio_nao_mexem_no_save(tmp_path, monkeypatch):
    monkeypatch.setattr(metricas_carreira, "_arquivo", lambda _: tmp_path / "m.jsonl")
    banco, sim_id = Path(caminho_banco()), _criar("Medido")["simulacao_id"]
    ultimas = {}
    antes = _linhas("SELECT * FROM simulacao")
    metricas_carreira.anotar(banco, sim_id, ultimas)
    metricas_carreira.anotar(banco, sim_id, ultimas)   # nada mudou: uma foto só
    assert _linhas("SELECT * FROM simulacao") == antes
    temporada_service.avancar(sim_id)
    metricas_carreira.anotar(banco, sim_id, ultimas)

    [resumo] = metricas_carreira.temporadas(banco)
    assert resumo["fotos"] == 2 and resumo["energia"][2] <= 100
    assert resumo["saldo"] == ultimas[sim_id]["saldo"] > 0
    assert resumo["entradas"]["luvas"] > 0 and resumo["atributos"][0]
    manager = temporada_service.iniciar(seed=1, clube_usuario="Taldo City")
    conn = conectar()
    try:
        assert metricas_carreira.foto(conn, manager) is None
    finally:
        conn.close()
