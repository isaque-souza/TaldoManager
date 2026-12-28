"""Pedido de saída, empréstimo e a vida sem clube do atleta da carreira."""

import random

import pytest

from app.db.conexao import conectar
from app.domain import atributos, emprestimo, propostas_jogador, rotina_jogador
from app.domain.rotina_jogador import achar_atleta
from app.repositories import oportunidade_jogador_repository as repo
from app.services import calendario_service, carreira_jogador_service
from app.services import carreira_jogador_temporada_service, temporada_service
from app.services import oportunidade_jogador_service as servico
from app.services.carreira_jogador_service import CarreiraJogadorInvalida
from tests.services.test_carreira_jogador_service import (
    _atleta, _criar, _editar_atleta, _linhas, _rng, client,
)
from tests.services.test_oportunidade_jogador_service import _mundo

visao = carreira_jogador_service.visao


def _atacante(nome, clube="Real Taldo", nivel=72):
    return _criar(nome, clube, funcao="Centroavante",
                  atributos=dict.fromkeys(atributos.LINHA, nivel))["simulacao_id"]


def _abertas(sim_id, tipo):
    return [p for p in visao(sim_id)["propostas"]
            if p["estado"] == "aberta" and p["tipo"] == tipo]


def _jogar_ate(sim_id, rodada):
    while True:
        sim = _linhas("SELECT * FROM simulacao WHERE id = ?", sim_id)[0]
        if sim["estado"] == "concluida" or sim["rodada_atual"] >= rodada:
            return sim
        assert temporada_service.avancar(sim_id) is not None


def _encerrar(sim_id):
    assert _jogar_ate(sim_id, 999)["estado"] == "concluida"


def _donos(sim_id):
    _, campeonato = _mundo(sim_id)
    return [c.nome for c in campeonato.clubes for j in c.jogadores if j.carreira_jogador_id]


def test_pedir_para_sair_traz_propostas_uma_vez_e_tem_preco():
    sim_id = _atacante("Quer Sair")
    _editar_atleta(sim_id, fama=10, bem_estar=50)
    rng = _rng(sim_id)
    assert servico.pedir(sim_id, "transferencia") in ("saida_aceita", "saida_dificil")
    primeiras = _abertas(sim_id, "transferencia")
    dados = visao(sim_id)
    assert primeiras and dados["situacao"]["pediu_saida"]
    assert dados["entrevista"]["tema"] == "pedido_saida"
    linha = _linhas("SELECT fama, bem_estar, a_venda FROM jogador "
                    "WHERE carreira_jogador_id IS NOT NULL")[0]
    assert linha == {"fama": 8, "bem_estar": 45, "a_venda": 1}
    assert _rng(sim_id) == rng
    with pytest.raises(CarreiraJogadorInvalida, match="já foi feito"):
        servico.pedir(sim_id, "transferencia")
    # desfazer e pedir de novo não sorteia outra leva
    assert servico.pedir(sim_id, "transferencia", desfazer=True) == "pedido_desfeito"
    assert visao(sim_id)["entrevista"] is None
    servico.pedir(sim_id, "transferencia")
    assert _abertas(sim_id, "transferencia") == primeiras


def test_clube_pede_menos_por_quem_quer_sair_menos_pelo_craque():
    sim, campeonato = _mundo(_atacante("Desconto"))
    clube, atleta = achar_atleta(campeonato, sim["carreira_jogador_id"])

    def valores():
        return {p.clube: p.valor for p in propostas_jogador.de_transferencia(
            atleta, clube, campeonato.clubes, random.Random(4),
            propostas_jogador.Momento(), True)}

    atleta.multa_rescisoria = None
    cheio = valores()
    atleta.a_venda = True
    assert not atleta.overall >= max(j.overall for j in clube.jogadores)
    com_pedido = valores()
    comuns = set(cheio) & set(com_pedido)
    assert comuns and all(com_pedido[c] < cheio[c] for c in comuns)
    atleta.overall = 99
    assert not propostas_jogador.aceita_desconto(atleta, clube)


def test_potencial_atrai_clubes_que_apostam():
    sim, campeonato = _mundo(_atacante("Promessa", nivel=62))
    clube, atleta = achar_atleta(campeonato, sim["carreira_jogador_id"])
    atleta.idade, atleta.overall, atleta.potencial = 18, 62, 88
    jovem = sum(propostas_jogador.quer(c, atleta) for c in campeonato.clubes)
    atleta.potencial = 64
    comum = sum(propostas_jogador.quer(c, atleta) for c in campeonato.clubes)
    assert jovem > comum


def test_emprestimo_ate_o_turno_vai_e_volta_com_o_mesmo_contrato():
    sim_id = _atacante("Emprestado")
    contrato = {k: _atleta(sim_id)[k] for k in ("salario", "contrato_anos")}
    base = f"/simulacoes/{sim_id}/carreira-jogador"
    assert client.post(f"{base}/pedidos", json={"tipo": "emprestimo"}).status_code == 409
    resposta = client.post(f"{base}/pedidos", json={"tipo": "emprestimo", "duracao": "turno"})
    assert resposta.status_code == 200 and resposta.json()["resultado"] == "emprestimo_pedido"
    p = _abertas(sim_id, "emprestimo")[0]
    assert p["duracao"] == "turno" and p["parte_salario"] in emprestimo.PARTES_SALARIO
    assert not p["pode_negociar"]
    with pytest.raises(CarreiraJogadorInvalida, match="salário é o do seu contrato"):
        servico.responder_proposta(sim_id, p["id"], "negociar", 10**8)
    saldo = visao(sim_id)["rotina"]["saldo"]
    assert servico.responder_proposta(sim_id, p["id"], "aceitar") == "emprestado"

    dados = visao(sim_id)
    assert dados["jogador"]["clube"] == p["clube"] and _donos(sim_id) == [p["clube"]]
    assert {k: dados["jogador"][k] for k in contrato} == contrato
    assert dados["rotina"]["saldo"] == saldo
    assert dados["situacao"]["emprestado_por"] == "Real Taldo"
    assert dados["situacao"]["pediu_emprestimo"] is None
    with pytest.raises(CarreiraJogadorInvalida, match="emprestado"):
        servico.pedir(sim_id, "transferencia")

    _jogar_ate(sim_id, 20)
    dados = visao(sim_id)
    assert dados["jogador"]["clube"] == "Real Taldo" and _donos(sim_id) == ["Real Taldo"]
    assert dados["situacao"]["emprestado_por"] is None
    assert dados["entrevista"]["tema"] == "volta"
    assert dados["proxima_partida"]["adversario"]   # nunca fica preso numa copa alheia
    assert dados["historico_temporadas"][0]["emprestado_ao"] == p["clube"]
    sim = _linhas("SELECT clube_usuario FROM simulacao WHERE id = ?", sim_id)[0]
    assert sim["clube_usuario"] == "Real Taldo"
    assert temporada_service.avancar(sim_id) is not None
    assert _linhas("PRAGMA foreign_key_check") == []


def test_volta_com_fase_de_copa_do_outro_clube_nao_prende_o_save(monkeypatch):
    """O empréstimo acaba numa rodada em que o clube de fora tem copa."""
    sim_id = _atacante("Volta Na Copa", clube="Taldo Phoenix")
    sim, campeonato = _mundo(sim_id)
    rodada, cup = next(
        (r, nome) for r in range(1, 19)
        for chave in campeonato.copa.chaves_da_rodada(r)
        for j in campeonato.copa.fases.get(chave) or []
        for nome in (j["mandante"], j["visitante"])
        if not any("Taldo Phoenix" in (x["mandante"], x["visitante"])
                   for x in campeonato.copa.fases[chave]))
    monkeypatch.setattr(emprestimo, "volta", lambda *a: rodada + 1)
    conn = conectar()
    try:
        with conn:
            repo.criar_proposta(
                conn, carreira_id=sim["carreira_jogador_id"], simulacao_id=sim_id, rodada=1,
                proposta=propostas_jogador.Proposta(
                    "emprestimo", cup, 10_000, 1, 1, 1, "reserva", duracao="turno", parte=50),
                data="2026-07-11")
            conn.execute("UPDATE jogador SET a_venda = 0")
    finally:
        conn.close()
    p = _abertas(sim_id, "emprestimo")[0]
    monkeypatch.setattr(emprestimo, "motivo_nao_empresta", lambda *a, **k: None)
    servico.responder_proposta(sim_id, p["id"], "aceitar")
    _jogar_ate(sim_id, rodada + 1)
    linha = _linhas("SELECT * FROM simulacao WHERE id = ?", sim_id)[0]
    assert linha["clube_usuario"] == "Taldo Phoenix" and linha["copa_pendente"] is None
    _, campeonato = _mundo(sim_id)
    for chave in campeonato.copa.chaves_da_rodada(rodada):
        assert all(j["vencedor"] for j in campeonato.copa.fases[chave])
    assert temporada_service.avancar(sim_id) is not None


def test_titular_nao_e_emprestado():
    sim_id = _atacante("Titular Absoluto", clube="Taldo Phoenix", nivel=80)
    _editar_atleta(sim_id, overall=95)
    with pytest.raises(CarreiraJogadorInvalida, match="titular"):
        servico.pedir(sim_id, "emprestimo", "temporada")
    assert visao(sim_id)["situacao"]["motivo_emprestimo"]


def test_recusar_renovacao_deixa_livre_sem_salario_ate_assinar(monkeypatch):
    sim_id = _atacante("Fica Livre", clube="Taldo Phoenix")
    _editar_atleta(sim_id, contrato_anos=1)
    _jogar_ate(sim_id, 20)
    renovacao = _abertas(sim_id, "renovacao")[0]
    servico.responder_proposta(sim_id, renovacao["id"], "recusar")
    _encerrar(sim_id)
    partidas = _linhas("SELECT partidas FROM jogador WHERE simulacao_id = ? "
                       "AND carreira_jogador_id IS NOT NULL", sim_id)[0]["partidas"]
    monkeypatch.setattr(propostas_jogador, "CHANCE_LIVRE", 1.0)
    nova = carreira_jogador_temporada_service.proxima_temporada(sim_id)["simulacao_id"]

    dados = visao(nova)
    assert dados["jogador"]["livre"] and dados["situacao"]["livre"] and _donos(nova) == []
    assert dados["entrevista"]["tema"] == "livre"
    assert dados["proxima_partida"]["adversario"] is None
    assert not any(d["compromissos"] for d in dados["rotina"]["semana"])
    assert dados["historico_temporadas"][0]["partidas"] >= partidas
    assert _abertas(nova, "livre")
    with pytest.raises(CarreiraJogadorInvalida, match="sem clube"):
        servico.pedir(nova, "transferencia")

    # os dias e as rodadas passam: sem salário, sem jogo, com o treino pessoal
    folha = "SELECT COUNT(*) AS n FROM movimento_financeiro_jogador WHERE categoria = 'salario'"
    antes = _linhas(folha)[0]["n"]
    carreira_jogador_service.treinar(nova, "finalizacao")
    calendario_service.continuar(nova)
    _jogar_ate(nova, 6)
    assert _linhas(folha)[0]["n"] == antes
    dados = visao(nova)
    assert dados["jogador"]["livre"] and dados["jogador"]["partidas"] == 0
    assert dados["jogador"]["energia"] == 100

    # fora da janela ele ainda assina, e as luvas são dele
    p = _abertas(nova, "livre")[0]
    saldo = dados["rotina"]["saldo"]
    assert servico.responder_proposta(nova, p["id"], "aceitar") == "aceita"
    dados = visao(nova)
    assert not dados["jogador"]["livre"] and _donos(nova) == [p["clube"]]
    assert dados["jogador"]["clube"] == p["clube"]
    assert dados["rotina"]["saldo"] == saldo + p["valor"]
    assert temporada_service.avancar(nova) is not None
    assert _linhas("PRAGMA foreign_key_check") == []


def test_temporada_inteira_sem_clube_vira_sem_ser_contratado():
    sim_id = _atacante("Ano Parado", clube="Taldo Phoenix")
    _editar_atleta(sim_id, contrato_anos=1, a_venda=True)
    _encerrar(sim_id)
    nova = carreira_jogador_temporada_service.proxima_temporada(sim_id)["simulacao_id"]
    assert visao(nova)["jogador"]["livre"]
    _encerrar(nova)
    assert visao(nova)["jogador"]["livre"]
    terceira = carreira_jogador_temporada_service.proxima_temporada(nova)["simulacao_id"]
    dados = visao(terceira)
    assert dados["jogador"]["livre"] and dados["jogador"]["idade"] == 20
    assert _abertas(terceira, "livre")
    assert _linhas("SELECT COUNT(*) AS n FROM jogador WHERE carreira_jogador_id IS NOT NULL"
                   )[0]["n"] == 3
    assert _linhas("PRAGMA foreign_key_check") == []


def test_lesao_sara_sem_clube():
    class Atleta:
        rodadas_lesao, jogos_suspensao, energia = 1, 0, 90

    rotina_jogador.rodada_sem_clube(Atleta)
    rotina_jogador.rodada_sem_clube(Atleta)
    assert (Atleta.rodadas_lesao, Atleta.jogos_suspensao, Atleta.energia) == (0, 0, 100)


def test_sempre_ha_proposta_para_quem_esta_livre():
    sim, campeonato = _mundo(_atacante("Ninguem Quer", nivel=40))
    clube, atleta = achar_atleta(campeonato, sim["carreira_jogador_id"])
    clube.jogadores.remove(atleta)
    atleta.potencial = atleta.overall
    assert propostas_jogador.de_livre(atleta, campeonato.clubes, random.Random(1), 1.0)
