"""Propostas de contrato e entrevistas do atleta da carreira."""

import json
import random

import pytest

from app.db.conexao import conectar
from app.domain import atributos, entrevistas_jogador, mercado, propostas_jogador, vontade
from app.domain.jogador import Jogador
from app.domain.rotina_jogador import achar_atleta
from app.repositories import oportunidade_jogador_repository as repo
from app.repositories import simulacao_repository as simulacao_repo
from app.services import carreira_jogador_service, carreira_jogador_temporada_service
from app.services import oportunidade_jogador_service as servico
from app.services import rotina_jogador_service, temporada_service
from app.services.carreira_jogador_service import CarreiraJogadorInvalida
from tests.services.test_carreira_jogador_service import (
    _atleta, _criar, _editar_atleta, _linhas, _rng, client,
)


# a temporada de um titular comum
AVALIADO = propostas_jogador.Momento(partidas=20, nota=6.8, minutos=1700, rodadas=20)
PERFIL = {"id": 1, "seed": 37, "criada_em": "x"}


def _atacante(nome, clube="Taldo Phoenix"):
    return _criar(nome, clube, funcao="Centroavante",
                  atributos=dict.fromkeys(atributos.LINHA, 80))["simulacao_id"]


def _mundo(sim_id):
    conn = conectar()
    try:
        sim = simulacao_repo.buscar(conn, sim_id)
        return sim, rotina_jogador_service.carregar_mundo(sim)
    finally:
        conn.close()


def _propor(sim_id, renovacao=False):
    """Põe no save as propostas que o mercado faria e devolve a primeira."""
    sim, campeonato = _mundo(sim_id)
    clube, atleta = achar_atleta(campeonato, sim["carreira_jogador_id"])
    rng = random.Random(1)
    if renovacao:
        atleta.contrato_anos = 1
        lista = [propostas_jogador.de_renovacao(atleta, clube, rng)]
    else:
        lista = propostas_jogador.de_transferencia(atleta, clube, campeonato.clubes, rng, AVALIADO, True)
    assert lista
    conn = conectar()
    try:
        with conn:
            for p in lista:
                repo.criar_proposta(conn, carreira_id=sim["carreira_jogador_id"],
                                    simulacao_id=sim_id, rodada=1, proposta=p,
                                    data=sim["data_atual"] or "2026-07-11")
    finally:
        conn.close()
    return _linhas("SELECT * FROM proposta_jogador WHERE simulacao_id = ? ORDER BY id", sim_id)


def test_propostas_seguem_o_mercado_e_a_semente(monkeypatch):
    sim_id = _atacante("Alvo Mercado")
    sim, campeonato = _mundo(sim_id)
    clube, atleta = achar_atleta(campeonato, sim["carreira_jogador_id"])
    por_nome = {c.nome: c for c in campeonato.clubes}

    def gerar():
        return propostas_jogador.de_transferencia(
            atleta, clube, campeonato.clubes, propostas_jogador.semente(PERFIL, 1, 20),
            AVALIADO, True)

    monkeypatch.setattr(propostas_jogador, "chance_de_interesse", lambda *a: 1.0)
    lista = gerar()
    assert lista == gerar() and 1 <= len(lista) <= propostas_jogador.MAX_INTERESSADOS
    for p in lista:
        comprador = por_nome[p.clube]
        assert comprador is not clube and not mercado.sao_rivais(clube, comprador)
        assert p.valor == mercado.preco_pedido(atleta, clube, comprador) <= comprador.dinheiro
        assert p.salario < p.salario_teto
    monkeypatch.setattr(propostas_jogador, "chance_de_interesse", lambda *a: 0.0)
    assert gerar() == []


def test_quem_procura_combina_com_o_nivel_e_a_fase():
    """Um 62 da segunda divisão não atrai gigantes; um 80 no mesmo clube, sim.
    Jogar bem e bastante aumenta a procura."""
    _, campeonato = _mundo(_atacante("Referencia"))
    prestigio = vontade.prestigio(campeonato.clubes)
    pequeno = next(c for c in campeonato.clubes if c.nome == "Luverdense")
    apagado = propostas_jogador.Momento(3, 6.3, 200, 38)
    destaque = propostas_jogador.Momento(34, 7.3, 2900, 38)

    def procura(nivel, potencial, idade, momento):
        atleta = Jogador("Em Teste", idade, "Atacante", nivel, potencial=potencial,
                         funcao="Centroavante", contrato_anos=2)
        pequeno.contratar_jogador(atleta)
        pesos = propostas_jogador.procura(atleta, pequeno, campeonato.clubes, momento)
        pequeno.jogadores.remove(atleta)
        total = sum(p for p, _, _ in pesos)
        return total, sum(p for p, c, _ in pesos if prestigio[c.nome] >= 60) / total

    for potencial in (68, 85):
        assert procura(62, potencial, 18, destaque)[1] < 0.05
    assert procura(80, 84, 22, destaque)[1] > 0.3
    assert procura(66, 72, 24, destaque)[0] > 1.2 * procura(66, 72, 24, apagado)[0]
    assert procura(66, 72, 24, apagado)[0] > procura(66, 66, 34, apagado)[0]


def test_sementes_mudam_com_o_save():
    def sorteio(**campos):
        return propostas_jogador.semente({**PERFIL, **campos}, 1, 20).random()

    assert sorteio() == sorteio() != sorteio(seed=38)
    assert sorteio(seed=None) != sorteio(seed=None, criada_em="y")


def test_aceitar_transferencia_move_o_atleta_uma_vez_e_preserva_o_rng():
    sim_id = _atacante("Muda De Clube")
    rng, saldo = _rng(sim_id), carreira_jogador_service.visao(sim_id)["rotina"]["saldo"]
    lista = _propor(sim_id)
    p = lista[0]
    _, antes = _mundo(sim_id)
    caixa = {c.nome: c.dinheiro for c in antes.clubes}

    assert servico.responder_proposta(sim_id, p["id"], "aceitar") == "aceita"

    _, depois = _mundo(sim_id)
    donos = [c.nome for c in depois.clubes for j in c.jogadores if j.carreira_jogador_id]
    assert donos == [p["clube"]]
    agora = {c.nome: c.dinheiro for c in depois.clubes}
    assert agora[p["clube"]] == caixa[p["clube"]] - p["valor"]
    assert agora["Taldo Phoenix"] == caixa["Taldo Phoenix"] + p["valor"]
    assert _rng(sim_id) == rng
    assert _linhas("SELECT clube_usuario FROM simulacao WHERE id = ?", sim_id
                   )[0]["clube_usuario"] == p["clube"]
    assert _linhas("SELECT clube_atual FROM carreira_jogador")[0]["clube_atual"] == p["clube"]
    assert [t["valor"] for t in _linhas("SELECT valor FROM transferencia")] == [p["valor"]]
    dados = carreira_jogador_service.visao(sim_id)
    assert dados["jogador"]["clube"] == p["clube"]
    assert (dados["jogador"]["salario"], dados["jogador"]["contrato_anos"]) == (
        p["salario"], p["anos"])
    assert dados["rotina"]["saldo"] == saldo + round(p["salario"] / 12)
    assert dados["entrevista"]["tema"] == "apresentacao"
    assert not [x for x in dados["propostas"] if x["estado"] == "aberta"]

    with pytest.raises(CarreiraJogadorInvalida, match="não está mais aberta"):
        servico.responder_proposta(sim_id, p["id"], "aceitar")
    # a temporada segue no clube novo
    assert temporada_service.avancar(sim_id) is not None
    assert _atleta(sim_id)["clube"] == p["clube"]
    assert _linhas("PRAGMA foreign_key_check") == []


def test_janela_fechada_e_copa_pendente_seguram_a_transferencia():
    sim_id = _atacante("Fora Da Janela")
    p = _propor(sim_id)[0]
    conn = conectar()
    try:
        with conn:
            conn.execute("UPDATE simulacao SET copa_pendente = 1 WHERE id = ?", (sim_id,))
        with pytest.raises(CarreiraJogadorInvalida, match="copa"):
            servico.responder_proposta(sim_id, p["id"], "aceitar")
        blob = json.loads(simulacao_repo.buscar(conn, sim_id)["estado_json"])
        blob["rodada"] = 5
        with conn:
            conn.execute("UPDATE simulacao SET copa_pendente = NULL, rodada_atual = 5, "
                         "estado_json = ? WHERE id = ?", (json.dumps(blob), sim_id))
    finally:
        conn.close()
    with pytest.raises(CarreiraJogadorInvalida, match="janela"):
        servico.responder_proposta(sim_id, p["id"], "aceitar")
    assert _atleta(sim_id)["clube"] == "Taldo Phoenix"
    assert _linhas("SELECT 1 FROM transferencia") == []


def test_pedir_mais_vale_uma_vez_e_o_clube_tem_limite():
    assert propostas_jogador.reagir_ao_pedido(100, 120, 110) == ("melhorou", 110)
    assert propostas_jogador.reagir_ao_pedido(100, 120, 130) == ("manteve", 100)
    assert propostas_jogador.reagir_ao_pedido(100, 120, 200) == ("retirou", 100)

    sim_id = _atacante("Negociador")
    p = _propor(sim_id)[0]
    with pytest.raises(CarreiraJogadorInvalida, match="maior"):
        servico.responder_proposta(sim_id, p["id"], "negociar", p["salario"])
    assert servico.responder_proposta(
        sim_id, p["id"], "negociar", p["salario_teto"]) == "melhorou"
    with pytest.raises(CarreiraJogadorInvalida, match="já respondeu"):
        servico.responder_proposta(sim_id, p["id"], "negociar", p["salario_teto"] + 1)
    vista = next(x for x in carreira_jogador_service.visao(sim_id)["propostas"]
                 if x["id"] == p["id"])
    assert vista["salario"] == p["salario_teto"] and not vista["pode_negociar"]
    assert "salario_teto" not in vista   # o limite do clube não vai para a tela


def test_renovar_troca_o_contrato_sem_trocar_de_clube():
    sim_id = _atacante("Renova Contrato")
    _editar_atleta(sim_id, contrato_anos=1)
    p = _propor(sim_id, renovacao=True)[0]
    assert servico.responder_proposta(sim_id, p["id"], "aceitar") == "aceita"
    atleta = _atleta(sim_id)
    assert (atleta["clube"], atleta["salario"], atleta["contrato_anos"]) == (
        "Taldo Phoenix", p["salario"], p["anos"])
    assert _linhas("SELECT 1 FROM transferencia") == []


def test_entrevista_muda_fama_e_bem_estar_uma_vez():
    sim_id = _atacante("Entrevistado")
    _editar_atleta(sim_id, fama=10, bem_estar=50)
    rng = _rng(sim_id)
    conn = conectar()
    try:
        with conn:
            repo.criar_entrevista(
                conn, carreira_id=1, simulacao_id=sim_id, tema="destaque",
                contexto={"clube": "Taldo Phoenix", "adversario": "Taldo City"},
                data="2026-07-11")
    finally:
        conn.close()
    e = carreira_jogador_service.visao(sim_id)["entrevista"]
    assert "Taldo City" in e["pergunta"] and len(e["respostas"]) == 3
    with pytest.raises(CarreiraJogadorInvalida, match="desconhecida"):
        servico.responder_entrevista(sim_id, e["id"], "nada")
    assert servico.responder_entrevista(sim_id, e["id"], "estrela") is True
    linha = _linhas("SELECT fama, bem_estar FROM jogador WHERE carreira_jogador_id IS NOT NULL")[0]
    assert linha == {"fama": 12, "bem_estar": 48}
    assert _rng(sim_id) == rng
    assert carreira_jogador_service.visao(sim_id)["entrevista"] is None
    with pytest.raises(CarreiraJogadorInvalida, match="já terminou"):
        servico.responder_entrevista(sim_id, e["id"], "estrela")


def test_tema_so_fala_do_jogo_se_houve_jogo():
    class Sempre:
        def random(self):
            return 0.0

    tema = entrevistas_jogador.tema_apos_jogo
    assert tema(None, False, Sempre()) == "banco"
    assert tema(None, False, Sempre(), houve_jogo=False) is None
    assert tema(None, False, Sempre(), podia_jogar=False) is None
    assert tema({"gols": 0, "nota": 5.0}, False, Sempre()) == "critica"
    assert tema({"gols": 1, "nota": 5.0}, False, Sempre()) == "destaque"
    assert tema(None, True, Sempre(), houve_jogo=False) == "sondagem"
    for dados in entrevistas_jogador.TEMAS:
        entrevistas_jogador.montar(dados, {"clube": "A", "adversario": "B"})


def test_rotas_e_temporada_com_propostas_da_janela(monkeypatch):
    """Joga até a janela do meio, onde chegam propostas, e vira a temporada."""
    monkeypatch.setattr(propostas_jogador, "chance_de_interesse", lambda *a: 1.0)
    sim_id = _atacante("Temporada Mercado")
    _editar_atleta(sim_id, contrato_anos=1)
    while _linhas("SELECT rodada_atual AS r FROM simulacao WHERE id = ?", sim_id)[0]["r"] < 20:
        assert temporada_service.avancar(sim_id) is not None
    abertas = [p for p in carreira_jogador_service.visao(sim_id)["propostas"]
               if p["estado"] == "aberta"]
    assert {"renovacao", "transferencia"} == {p["tipo"] for p in abertas}

    base = f"/simulacoes/{sim_id}/carreira-jogador"
    recusada = next(p for p in abertas if p["tipo"] == "renovacao")
    resposta = client.post(f"{base}/propostas/{recusada['id']}", json={"acao": "recusar"})
    assert resposta.status_code == 200 and resposta.json()["resultado"] == "recusada"
    assert client.post(f"{base}/propostas/{recusada['id']}",
                       json={"acao": "aceitar"}).status_code == 409
    assert client.post(f"{base}/propostas/{recusada['id']}",
                       json={"acao": "outra"}).status_code == 422
    entrevista = resposta.json()["entrevista"]
    assert entrevista["tema"] == "sondagem"
    assert client.post(f"{base}/entrevista/{entrevista['id']}",
                       json={"resposta": "foco"}).status_code == 200

    while _linhas("SELECT estado FROM simulacao WHERE id = ?", sim_id)[0]["estado"] != "concluida":
        assert temporada_service.avancar(sim_id) is not None
    assert not _linhas("SELECT 1 FROM proposta_jogador WHERE estado = 'aberta'")
    nova = carreira_jogador_temporada_service.proxima_temporada(sim_id)["simulacao_id"]
    dados = carreira_jogador_service.visao(nova)
    da_virada = [p for p in dados["propostas"] if p["estado"] == "aberta"]
    # recusou renovar no último ano: começa livre, com propostas para assinar
    assert {p["tipo"] for p in da_virada} == {"livre"}
    assert dados["entrevista"]["tema"] == "livre"
    assert servico.responder_proposta(nova, da_virada[0]["id"], "aceitar") == "aceita"
    assert _linhas("PRAGMA foreign_key_check") == []
