import json
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.api.schemas import NovaCarreiraJogador
from app.db.conexao import conectar
from app.domain import atributos
from app.domain.campeonato import Campeonato
from app.main import app
from app.repositories import carreira_jogador_repository as carreira_repo
from app.repositories import jogador_repository as jogador_repo
from app.repositories import simulacao_repository as simulacao_repo
from app.services import calendario_service, rotina_jogador_service
from app.services import carreira_jogador_service, carreira_jogador_temporada_service
from app.services import simulacao_service, temporada_service
from app.services.carreira_jogador_service import CarreiraJogadorInvalida


client = TestClient(app)


def _dados(nome="Atleta Carreira", clube="Taldo Phoenix", **campos):
    padrao = {
        "nome": nome,
        "idade": 18,
        "nacionalidade": "BRA",
        "pe_dominante": "direito",
        "funcao": "Goleiro",
        "secundarias": [],
        "atributos": {"reflexos": 80, "posicionamento": 80},
        "potencial": 90,
        "clube": clube,
        "seed": 37,
    }
    padrao.update(campos)
    return NovaCarreiraJogador(**padrao)


def _criar(nome="Atleta Carreira", clube="Taldo Phoenix", **campos):
    return carreira_jogador_service.iniciar(_dados(nome, clube, **campos))


def test_criacao_persiste_perfil_contrato_e_jogador_do_universo():
    criada = _criar()
    conn = conectar()
    try:
        sim = simulacao_repo.buscar(conn, criada["simulacao_id"])
        perfil = carreira_repo.buscar(conn, criada["carreira_jogador_id"])
        atleta = jogador_repo.buscar_da_carreira(
            conn, criada["simulacao_id"], criada["carreira_jogador_id"]
        )
        assert sim["modo_jogo"] == "jogador"
        assert sim["carreira_jogador_id"] == perfil["id"]
        assert atleta["carreira_jogador_id"] == perfil["id"]
        assert atleta["contrato_anos"] == 2
        assert atleta["salario"] > 0
        assert atleta["clube"] == "Taldo Phoenix"
        perfil_atributos = atributos.calcular(
            atleta["nome"], atleta["posicao"], atleta["funcao"],
            atleta["overall"], json.loads(atleta["atributos_bonus"]),
        )
        assert perfil_atributos == {"reflexos": 80, "posicionamento": 80}
    finally:
        conn.close()


def test_treino_persiste_progressao_e_respeita_intervalo_semanal():
    criada = _criar("Treino Persistente")
    antes = carreira_jogador_service.visao(criada["simulacao_id"])
    valor_antes = antes["jogador"]["atributos"]["reflexos"]
    energia_antes = antes["jogador"]["energia"]

    depois = carreira_jogador_service.treinar(criada["simulacao_id"], "reflexos")
    # a sessão anda uma parte do ponto, e a ficha mostra o caminho
    assert depois["jogador"]["atributos"]["reflexos"] == valor_antes
    assert 0 < depois["jogador"]["progresso"]["reflexos"] < 50
    assert 0 < depois["historico_treinos"][0]["ganho"] < 0.5
    assert depois["jogador"]["energia"] == energia_antes - 12
    assert len(depois["historico_treinos"]) == 1
    assert depois["historico_treinos"][0]["atributo_antes"] == valor_antes

    with pytest.raises(CarreiraJogadorInvalida, match="ainda não está disponível"):
        carreira_jogador_service.treinar(criada["simulacao_id"], "reflexos")

    conn = conectar()
    try:
        atleta = jogador_repo.buscar_da_carreira(
            conn, criada["simulacao_id"], criada["carreira_jogador_id"]
        )
        assert json.loads(atleta["atributos_bonus"])["reflexos"] > 0
        assert conn.execute(
            "SELECT COUNT(*) FROM treino_jogador WHERE carreira_jogador_id = ?",
            (criada["carreira_jogador_id"],),
        ).fetchone()[0] == 1
    finally:
        conn.close()


def test_formulario_sugere_clube_com_espaco_para_o_atleta():
    rota = "/carreiras-jogador/oportunidades"
    resposta = client.get(rota, params={"funcao": "Meia central", "nivel": 66})
    assert resposta.status_code == 200
    dados = resposta.json()
    chance = {c["clube"]: c["chance"] for c in dados["clubes"]}
    assert chance[dados["sugerido"]] == "titular"
    assert chance["Taldo Phoenix"] in ("titular", "disputa")
    assert chance["Real Madrid"] == "dificil" and len(chance) == 160
    assert client.get(rota, params={"funcao": "Meia central", "nivel": 40}).json()["sugerido"]
    assert client.get(rota, params={"funcao": "Gandula", "nivel": 66}).status_code == 400


def test_manager_segue_padrao_e_carreira_bloqueia_decisoes_de_clube():
    manager_id = temporada_service.iniciar(seed=12, clube_usuario="Taldo City")
    criada = _criar("Limite Atleta")
    manager = simulacao_service.carregar_temporada(manager_id)
    assert manager["modo_jogo"] == "manager"
    assert manager["carreira_jogador_id"] is None

    resposta = client.post(
        f"/simulacoes/{criada['simulacao_id']}/planos", json={"nome": "Plano"}
    )
    assert resposta.status_code == 403


def test_jogador_participa_no_motor_e_mantem_identidade_na_proxima_temporada():
    criada = _criar("Identidade Longa")
    sim_id = criada["simulacao_id"]
    carreira_id = criada["carreira_jogador_id"]

    rodada = temporada_service.avancar(sim_id)
    assert rodada["modo_jogo"] == "jogador"
    conn = conectar()
    try:
        atleta = jogador_repo.buscar_da_carreira(conn, sim_id, carreira_id)
        assert atleta["partidas"] == 1
        log = simulacao_service.game_log_jogador(sim_id, atleta["id"])
        assert len(log["jogos"]) == 1
        atuacao = log["jogos"][0]
        assert atuacao["posicao"] == "Goleiro"
        assert atuacao["minutos"] > 0
        assert "finalizacoes" in atuacao and "nota" in atuacao
    finally:
        conn.close()

    while not temporada_service.proxima_rodada(sim_id)["concluida"]:
        temporada_service.avancar(sim_id)

    criada2 = carreira_jogador_temporada_service.proxima_temporada(sim_id)
    assert criada2["temporada"] == 2
    assert criada2["carreira_jogador_id"] == carreira_id
    conn = conectar()
    try:
        anterior = jogador_repo.buscar_da_carreira(conn, sim_id, carreira_id)
        proximo = jogador_repo.buscar_da_carreira(conn, criada2["simulacao_id"], carreira_id)
        assert anterior["id"] != proximo["id"]
        # a virada não mexe em nada do que ele construiu
        assert json.loads(proximo["atributos_bonus"]) == json.loads(anterior["atributos_bonus"])
        assert (proximo["overall"], proximo["potencial"]) == (
            anterior["overall"], anterior["potencial"])
        assert anterior["overall"] > 80 and proximo["idade"] == anterior["idade"] + 1
        assert conn.execute(
            "SELECT COUNT(DISTINCT simulacao_id) FROM jogador WHERE carreira_jogador_id = ?",
            (carreira_id,),
        ).fetchone()[0] == 2
    finally:
        conn.close()


def test_migracao_e_integridade_das_novas_tabelas():
    conn = conectar()
    try:
        tabelas = {
            r["name"] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert {"carreira_jogador", "treino_jogador"} <= tabelas
        colunas = {r["name"] for r in conn.execute("PRAGMA table_info(atuacao)")}
        assert {"posicao", "finalizacoes", "passes_chave", "lesao_rodadas"} <= colunas
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        conn.close()


# --- rotina pessoal ligada ao calendário ------------------------------------

def _linhas(sql, *args):
    conn = conectar()
    try:
        return [dict(r) for r in conn.execute(sql, args)]
    finally:
        conn.close()


def _atleta(sim_id):
    return carreira_jogador_service.visao(sim_id)["jogador"]


def _rng(sim_id):
    return json.loads(_linhas(
        "SELECT estado_json FROM simulacao WHERE id = ?", sim_id)[0]["estado_json"])["rng"]


def _editar_atleta(sim_id, **campos):
    """Muda o atleta direto no estado vivo do save."""
    conn = conectar()
    try:
        blob = json.loads(simulacao_repo.buscar(conn, sim_id)["estado_json"])
        for clube in blob["clubes"].values():
            for j in clube["jogadores"].values():
                if j.get("carreira_jogador_id"):
                    j.update(campos)
        with conn:
            conn.execute("UPDATE simulacao SET estado_json = ? WHERE id = ?",
                         (json.dumps(blob), sim_id))
    finally:
        conn.close()


# a temporada 1 começa no sábado, 11 jul 2026; a rodada 1 é em 8 ago
def test_dias_que_passam_aplicam_a_agenda_uma_vez_so():
    sim_id = _criar("Rotina Diaria")["simulacao_id"]
    _editar_atleta(sim_id, energia=50)
    rng = _rng(sim_id)
    saldo = carreira_jogador_service.visao(sim_id)["rotina"]["saldo"]
    assert saldo == round(_atleta(sim_id)["salario"] / 12)   # as luvas

    rotina_jogador_service.agendar(sim_id, "2026-07-11", "10:00", "recuperacao")
    rotina_jogador_service.agendar(sim_id, "2026-07-12", "20:00", "vida_social")
    assert _atleta(sim_id)["energia"] == 50   # marcar não aplica nada

    calendario_service.avancar_dia(sim_id)
    dados = carreira_jogador_service.visao(sim_id)
    assert dados["data"] == "2026-07-12"
    assert dados["jogador"]["energia"] == 62
    assert dados["rotina"]["saldo"] == saldo - 70

    calendario_service.avancar_dia(sim_id)   # fecha o domingo e chega a segunda
    dados = carreira_jogador_service.visao(sim_id)
    assert dados["jogador"]["energia"] == 58
    # 60 + 3 da vida social, e a segunda puxa um quarto do caminho até 50
    assert dados["jogador"]["bem_estar"] == 60
    assert dados["rotina"]["saldo"] == saldo - 70 - 120
    estados = _linhas("SELECT estado FROM agenda_jogador ORDER BY data")
    assert [e["estado"] for e in estados] == ["concluida", "concluida"]

    calendario_service.avancar_dia(sim_id)   # nada marcado: nada se repete
    dados = carreira_jogador_service.visao(sim_id)
    assert (dados["jogador"]["energia"], dados["rotina"]["saldo"]) == (58, saldo - 190)
    assert len(_linhas("SELECT 1 FROM movimento_financeiro_jogador WHERE tipo = 'despesa'")) == 2
    assert _rng(sim_id) == rng   # a rotina não mexe no determinismo do save
    # as três cópias do bem-estar andam juntas
    assert _linhas("SELECT bem_estar FROM carreira_jogador")[0]["bem_estar"] == 60
    assert _linhas("SELECT bem_estar FROM jogador WHERE carreira_jogador_id IS NOT NULL"
                   )[0]["bem_estar"] == 60


def test_treino_imediato_preserva_o_rng_do_save():
    sim_id = _criar("Treino Deterministico")["simulacao_id"]
    rng = _rng(sim_id)
    carreira_jogador_service.treinar(sim_id, "reflexos")
    assert _rng(sim_id) == rng


def test_salario_cai_uma_vez_no_primeiro_dia_do_mes():
    sim_id = _criar("Salario Mensal")["simulacao_id"]
    calendario_service.continuar(sim_id)   # até 8 ago, o dia do jogo
    calendario_service.continuar(sim_id)   # já está nele: nada acontece
    salarios = _linhas("SELECT data, valor FROM movimento_financeiro_jogador "
                       "WHERE categoria = 'salario'")
    assert salarios == [{"data": "2026-08-01", "valor": round(_atleta(sim_id)["salario"] / 12)}]


def test_rotina_do_dia_do_jogo_vale_antes_do_apito_e_o_resto_depois(monkeypatch):
    sim_id = _criar("Dia De Jogo")["simulacao_id"]
    _editar_atleta(sim_id, energia=40)
    calendario_service.continuar(sim_id)
    rotina_jogador_service.agendar(sim_id, "2026-08-08", "10:00", "descanso")
    rotina_jogador_service.agendar(sim_id, "2026-08-08", "20:00", "alimentacao")
    with pytest.raises(CarreiraJogadorInvalida, match="Horário ocupado"):
        rotina_jogador_service.agendar(sim_id, "2026-08-08", "15:30", "fisioterapia")
    with pytest.raises(CarreiraJogadorInvalida, match="Dia de jogo"):
        rotina_jogador_service.agendar(sim_id, "2026-08-08", "07:00", "academia")

    no_apito = []
    original = Campeonato.jogar_rodada

    def espiar(self, *args, **kwargs):
        no_apito.append(next(j.energia for c in self.clubes for j in c.jogadores
                             if j.carreira_jogador_id))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Campeonato, "jogar_rodada", espiar)
    temporada_service.avancar(sim_id)
    assert no_apito == [48]
    estados = _linhas("SELECT atividade, estado FROM agenda_jogador ORDER BY inicio_minuto")
    assert [e["estado"] for e in estados] == ["concluida", "agendada"]
    with pytest.raises(CarreiraJogadorInvalida, match="já passou"):
        rotina_jogador_service.agendar(sim_id, "2026-08-08", "08:00", "recuperacao")
    calendario_service.avancar_dia(sim_id)
    assert _linhas("SELECT estado FROM agenda_jogador WHERE atividade = 'alimentacao'"
                   ) == [{"estado": "concluida"}]


def test_agenda_respeita_clube_limites_e_permite_remarcar():
    sim_id = _criar("Agenda Cheia")["simulacao_id"]
    agendar = rotina_jogador_service.agendar
    for args, motivo in [
        (("2026-07-14", "10:00", "alimentacao"), "Treino do clube"),
        (("2026-07-14", "15:00", "academia"), "carga dupla"),
        (("2026-07-10", "10:00", "descanso"), "próximos sete dias"),
        (("2026-07-18", "10:00", "descanso"), "próximos sete dias"),
        (("2026-07-13", "23:00", "vida_social"), "caber entre"),
        (("2026-07-13", "10:00", "surfe"), "desconhecida"),
        (("2026-07-13", "10:00", "treino_individual", "drible"), "Foco"),
    ]:
        with pytest.raises(CarreiraJogadorInvalida, match=motivo):
            agendar(sim_id, *args)

    agendar(sim_id, "2026-07-13", "10:00", "academia")
    with pytest.raises(CarreiraJogadorInvalida, match="Horário ocupado"):
        agendar(sim_id, "2026-07-13", "11:00", "alimentacao")
    with pytest.raises(CarreiraJogadorInvalida, match="já está marcada"):
        agendar(sim_id, "2026-07-13", "18:00", "academia")
    agendar(sim_id, "2026-07-15", "10:00", "academia")
    with pytest.raises(CarreiraJogadorInvalida, match="limite"):
        agendar(sim_id, "2026-07-17", "10:00", "academia")

    primeira = _linhas("SELECT id FROM agenda_jogador ORDER BY data")[0]["id"]
    rotina_jogador_service.desmarcar(sim_id, primeira)
    agendar(sim_id, "2026-07-13", "10:00", "academia")   # o horário ficou livre
    agendar(sim_id, "2026-07-12", "10:00", "treino_individual", "reflexos")
    with pytest.raises(CarreiraJogadorInvalida, match="sete dias de intervalo"):
        agendar(sim_id, "2026-07-17", "10:00", "treino_individual", "reflexos")


def test_sem_saldo_ou_condicao_a_atividade_cai_sem_cobrar():
    sim_id = _criar("Sem Condicao")["simulacao_id"]
    _editar_atleta(sim_id, rodadas_lesao=3, energia=50)
    rotina_jogador_service.agendar(sim_id, "2026-07-11", "08:00", "academia")
    rotina_jogador_service.agendar(sim_id, "2026-07-11", "14:00", "fisioterapia")
    rotina_jogador_service.agendar(sim_id, "2026-07-12", "14:00", "alimentacao")
    conn = conectar()
    with conn:
        conn.execute("UPDATE carteira_jogador SET saldo = 100")
    conn.close()
    calendario_service.avancar_dia(sim_id)
    calendario_service.avancar_dia(sim_id)
    linhas = _linhas("SELECT atividade, estado, resultado FROM agenda_jogador ORDER BY id")
    assert [l["estado"] for l in linhas] == ["cancelada", "concluida", "cancelada"]
    assert "Saldo" in json.loads(linhas[2]["resultado"])["motivo"]
    dados = carreira_jogador_service.visao(sim_id)
    assert dados["rotina"]["saldo"] == 10
    assert dados["jogador"]["rodadas_lesao"] == 2


def test_avanco_concorrente_nao_aplica_a_rotina_duas_vezes():
    sim_id = _criar("Duas Abas")["simulacao_id"]
    rotina_jogador_service.agendar(sim_id, "2026-07-11", "10:00", "alimentacao")
    conn = conectar()
    try:
        sim = simulacao_repo.buscar(conn, sim_id)
        plano = rotina_jogador_service.planejar(conn, sim, date(2026, 7, 12))
        calendario_service.avancar_dia(sim_id)   # a outra aba chegou antes
        with pytest.raises(CarreiraJogadorInvalida, match="outra aba"):
            with conn:
                rotina_jogador_service.gravar(conn, sim, plano)
    finally:
        conn.close()
    assert len(_linhas("SELECT 1 FROM movimento_financeiro_jogador WHERE tipo = 'despesa'")) == 1


def test_rotas_da_rotina_e_bloqueio_das_outras_exclusoes():
    sim_id = _criar("Rotas Rotina")["simulacao_id"]
    url = f"/simulacoes/{sim_id}/carreira-jogador/rotina"
    r = client.post(url, json={"data": "2026-07-12", "hora": "10:00", "atividade": "descanso"})
    assert r.status_code == 201
    marcada = r.json()["rotina"]["semana"][1]["atividades"][0]
    assert client.post(url, json={"data": "2026-07-12", "hora": "10:00",
                                  "atividade": "alimentacao"}).status_code == 409
    assert client.delete(f"{url}/{marcada['id']}").status_code == 200
    assert client.delete(f"{url}/{marcada['id']}").status_code == 409
    assert client.delete(f"/simulacoes/{sim_id}/planos/1").status_code == 403
    for forma in (f"{sim_id}.0", f"+{sim_id}", f"%20{sim_id}"):   # o mesmo id, disfarçado
        r = client.post(f"/simulacoes/{forma}/planos", json={"nome": "Plano"})
        assert r.status_code == 404


def test_copa_espera_a_quarta_e_a_virada_mantem_carteira_e_agenda():
    """Uma temporada inteira com rotina: a copa é jogada na quarta, cada
    salário cai uma vez e a carteira fecha com os lançamentos."""
    criada = _criar(   # um clube que joga as copas
        "Temporada Completa", "Real Taldo", funcao="Centroavante",
        atributos=dict.fromkeys(atributos.LINHA, 80),
    )
    sim_id, carreira_id = criada["simulacao_id"], criada["carreira_jogador_id"]
    copas = 0
    while True:
        sim = _linhas("SELECT * FROM simulacao WHERE id = ?", sim_id)[0]
        if sim["estado"] == "concluida":
            break
        if sim["copa_pendente"]:
            copas += 1
            proxima = carreira_jogador_service.visao(sim_id)["proxima_partida"]
            assert date.fromisoformat(proxima["data"]).weekday() == 2
            rotina_jogador_service.agendar(
                sim_id, (date.fromisoformat(sim["data_atual"]) + timedelta(days=1)).isoformat(),
                "10:00", "recuperacao")
        assert temporada_service.avancar(sim_id) is not None
    assert copas >= 1
    assert _linhas("SELECT COUNT(*) AS n FROM agenda_jogador WHERE estado = 'concluida'"
                   )[0]["n"] == copas
    dados = carreira_jogador_service.visao(sim_id)   # lê as copas do histórico
    assert dados["totais_carreira"]["partidas"] > 0 and dados["rotina"]["semana"] == []

    nova = carreira_jogador_temporada_service.proxima_temporada(sim_id)
    depois = carreira_jogador_service.visao(nova["simulacao_id"])
    assert depois["jogador"]["bem_estar"] == dados["jogador"]["bem_estar"]
    meses = [r["data"] for r in _linhas(
        "SELECT data FROM movimento_financeiro_jogador WHERE categoria = 'salario' ORDER BY data")]
    assert meses == [date(2026 + (m > 12), (m - 1) % 12 + 1, 1).isoformat() for m in range(8, 20)]
    soma = _linhas("SELECT SUM(CASE tipo WHEN 'entrada' THEN valor ELSE -valor END) AS s "
                   "FROM movimento_financeiro_jogador WHERE carreira_jogador_id = ?", carreira_id)
    assert depois["rotina"]["saldo"] == soma[0]["s"]
    assert _linhas("PRAGMA foreign_key_check") == []


def test_atleta_substituido_na_copa_aparece_no_historico():
    criada = _criar("Sai Na Copa")
    conn = conectar()
    try:
        sim = simulacao_repo.buscar(conn, criada["simulacao_id"])
        blob = json.loads(sim["estado_json"])
        copa = blob["copa"]["copas"][0]
        jogo = copa["fases"][copa["ordem"][0]][0]
        jogo.update(vencedor=jogo["mandante"], gols_mandante=1, gols_visitante=0, atuacoes=[{
            "jogador": "Sai Na Copa", "clube": jogo["mandante"], "titular": True,
            "entrou_min": None, "saiu_min": 70, "gols": 0, "assistencias": 0, "nota": 7,
        }])
        with conn:
            conn.execute("UPDATE simulacao SET estado_json = ?", (json.dumps(blob),))
        _, jogos = carreira_jogador_service._jogos_de_copa(conn, criada["carreira_jogador_id"])
        assert [j["minutos"] for j in jogos] == [70]
    finally:
        conn.close()


def test_carreira_fica_no_mundo_e_nas_ligas_do_save_depois_da_virada(mundo_api, monkeypatch):
    """Num mundo da API (v2.7), com clube de fora da Liga Taldo: a segunda
    temporada segue no mesmo mundo, com todas as ligas, e joga."""
    monkeypatch.setattr(carreira_jogador_service, "MUNDO_PADRAO", mundo_api["id"])
    with pytest.raises(CarreiraJogadorInvalida, match="já existe"):
        _criar("João Silva", "Chelsea")   # o nome que aparece, não a chave
    with pytest.raises(CarreiraJogadorInvalida, match="nome válido"):
        _criar("apif:123", "Chelsea")

    sim_id = _criar("Atleta Mundo", "Chelsea")["simulacao_id"]
    while _linhas("SELECT estado FROM simulacao WHERE id = ?", sim_id)[0]["estado"] != "concluida":
        temporada_service.avancar(sim_id)
    nova = carreira_jogador_temporada_service.proxima_temporada(sim_id)["simulacao_id"]

    antes, depois = _linhas("SELECT mundo, ligas FROM simulacao ORDER BY id")
    assert (antes["mundo"], depois["mundo"]) == ("api", "api")
    assert sorted(json.loads(antes["ligas"])) == sorted(json.loads(depois["ligas"]))
    assert len(json.loads(depois["ligas"])) == 8

    temporada_service.avancar(nova)
    resposta = client.get(f"/simulacoes/{nova}/carreira-jogador")
    assert resposta.status_code == 200
    assert resposta.json()["jogador"]["nome"] == "Atleta Mundo"
    assert "apif:" not in resposta.text
