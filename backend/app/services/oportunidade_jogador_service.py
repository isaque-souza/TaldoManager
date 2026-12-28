"""Propostas de contrato e entrevistas do atleta, ligadas ao mercado e às
partidas do save.

Chegam junto com a rodada (`depois_da_rodada`) e com a temporada nova
(`abrir_temporada`), na transação de quem as joga. Transferência fechada
aqui é uma transferência do jogo: move o atleta de elenco, paga o vendedor e
entra no histórico do mercado.
"""

import json

from app.db.conexao import conectar
from app.domain import calendario, contrato, entrevistas_jogador as entrevistas
from app.domain import fama, mercado, propostas_jogador as regras
from app.domain import rotina_jogador
from app.domain.rotina_jogador import CarreiraJogadorInvalida, achar_atleta
from app.domain.temporada import snapshot_estado
from app.repositories import carreira_jogador_repository as carreira_repo
from app.repositories import clube_repository as clube_repo
from app.repositories import jogador_repository as jogador_repo
from app.repositories import oportunidade_jogador_repository as repo
from app.repositories import simulacao_repository as simulacao_repo
from app.repositories import transferencia_repository as transferencia_repo
from app.repositories import vida_jogador_repository as vida_repo
from app.services import rotina_jogador_service, simulacao_service


# ---------------------------------------------------------------------------
# o que chega
# ---------------------------------------------------------------------------

def _da_janela(campeonato, clube, atleta, carreira_id, temporada, partidas, nota,
               recusou_renovar=False):
    rodada = campeonato.rodada
    rng = regras.semente(carreira_id, temporada, rodada)
    chance = regras.chance_de_interesse(partidas, nota, recusou_renovar)
    propostas = regras.de_transferencia(atleta, clube, campeonato.clubes, rng, chance)
    if rodada > 1:
        # na virada o contrato acabou de ser resolvido: renovar é no meio
        renovacao = regras.de_renovacao(atleta, clube, rng)
        if renovacao:
            propostas.insert(0, renovacao)
    return propostas


def planejar_rodada(sim, campeonato, atuacoes, adversario, podia_jogar, concluida):
    """Depois do jogo, em memória: o que a rodada trouxe para o atleta.
    `adversario`: None se o clube folgou."""
    carreira_id = sim["carreira_jogador_id"]
    clube, atleta = achar_atleta(campeonato, carreira_id)
    if atleta is None or clube is None or concluida:
        return {"propostas": [], "tema": None, "rodada": None}
    propostas = []
    if mercado.janela_aberta(campeonato.rodada):
        propostas = _da_janela(campeonato, clube, atleta, carreira_id, sim["temporada"],
                               atleta.partidas, atleta.nota_media())
    atuacao = next((a for a in atuacoes if a["jogador"] == atleta.nome), None)
    tema = entrevistas.tema_apos_jogo(
        atuacao, any(p.tipo == regras.TRANSFERENCIA for p in propostas),
        entrevistas.semente(carreira_id, sim["temporada"], campeonato.rodada),
        houve_jogo=adversario is not None, podia_jogar=podia_jogar,
    )
    return {"propostas": propostas, "tema": tema, "rodada": campeonato.rodada,
            "contexto": {"clube": clube.nome, "adversario": adversario}}


def gravar_rodada(conn, sim, plano, dia, concluida):
    """Na transação da rodada: o que não foi respondido cai, o novo entra."""
    data = dia.isoformat()
    repo.expirar_entrevistas(conn, sim["id"], data)
    # a proposta de outro clube vale até o próximo jogo; a renovação, até o
    # fim da temporada
    repo.expirar_propostas(conn, sim["id"], data, None if concluida else regras.TRANSFERENCIA)
    for p in plano["propostas"]:
        repo.criar_proposta(conn, carreira_id=sim["carreira_jogador_id"],
                            simulacao_id=sim["id"], rodada=plano["rodada"],
                            proposta=p, data=data)
    if plano["tema"]:
        repo.criar_entrevista(conn, carreira_id=sim["carreira_jogador_id"],
                              simulacao_id=sim["id"], tema=plano["tema"],
                              contexto=plano["contexto"], data=data)


def planejar_temporada(conn, sim, campeonato, atleta, clube, temporada, final):
    """A janela da pré-temporada. `final`: a linha do atleta na temporada que
    acabou, cujos números atraem (ou não) os interessados."""
    return _da_janela(
        campeonato, clube, atleta, sim["carreira_jogador_id"], temporada,
        final["partidas"], final["nota_media"], repo.recusou_renovar(conn, sim["id"]),
    )


def abrir_temporada(conn, carreira_id, nova_id, propostas, clube, dia):
    for p in propostas:
        repo.criar_proposta(conn, carreira_id=carreira_id, simulacao_id=nova_id,
                            rodada=1, proposta=p, data=dia.isoformat())
    if propostas:
        repo.criar_entrevista(conn, carreira_id=carreira_id, simulacao_id=nova_id,
                              tema="sondagem", contexto={"clube": clube, "adversario": None},
                              data=dia.isoformat())


# ---------------------------------------------------------------------------
# responder
# ---------------------------------------------------------------------------

def _aberta(conn, sim, proposta_id):
    p = repo.proposta(conn, sim["id"], proposta_id)
    if p is None or p["estado"] != "aberta":
        raise CarreiraJogadorInvalida("Essa proposta não está mais aberta")
    return p


def responder_proposta(simulacao_id, proposta_id, acao, salario=None):
    """`acao`: aceitar, recusar ou negociar (com o `salario` pedido). Devolve
    o que aconteceu, para a tela; None se o save não existe."""
    conn = conectar()
    try:
        sim = rotina_jogador_service.sim_aberta(conn, simulacao_id)
        if sim is None:
            return None
        p = _aberta(conn, sim, proposta_id)
        hoje = rotina_jogador_service.data_de(sim)
        if acao == "recusar":
            with conn:
                rotina_jogador_service.travar(conn, sim)
                _encerrar(conn, p, "recusada", hoje)
            return "recusada"
        if acao == "negociar":
            return _negociar(conn, sim, p, salario, hoje)
        if acao == "aceitar":
            return _aceitar(conn, sim, p, hoje)
        raise CarreiraJogadorInvalida("Resposta desconhecida")
    finally:
        conn.close()


def _encerrar(conn, p, estado, dia):
    if not repo.encerrar_proposta(conn, p["id"], estado, dia.isoformat()):
        raise CarreiraJogadorInvalida("Essa proposta não está mais aberta")


def _negociar(conn, sim, p, salario, hoje):
    if p["negociada"]:
        raise CarreiraJogadorInvalida("O clube já respondeu ao seu pedido: aceite ou recuse")
    if salario is None:
        raise CarreiraJogadorInvalida("Diga o salário que você quer")
    try:
        resultado, final = regras.reagir_ao_pedido(p["salario"], p["salario_teto"], salario)
    except ValueError as exc:
        raise CarreiraJogadorInvalida(str(exc)) from exc
    with conn:
        rotina_jogador_service.travar(conn, sim)
        if resultado == "retirou":
            _encerrar(conn, p, "retirada", hoje)
        else:
            repo.registrar_pedido(conn, p["id"], final)
    return resultado


def _aceitar(conn, sim, p, hoje):
    transferencia = p["tipo"] == regras.TRANSFERENCIA
    if transferencia and sim["copa_pendente"]:
        raise CarreiraJogadorInvalida("Jogue antes a partida da copa que está marcada")
    carreira_id = sim["carreira_jogador_id"]
    campeonato = rotina_jogador_service.carregar_mundo(sim)
    atual, atleta = achar_atleta(campeonato, carreira_id)
    if atual is None:
        raise CarreiraJogadorInvalida("O atleta não está integrado a um elenco")
    destino = next((c for c in campeonato.clubes if c.nome == p["clube"]), None)
    if transferencia:
        if destino is None or not mercado.janela_aberta(campeonato.rodada):
            raise CarreiraJogadorInvalida("A janela de transferências está fechada")
        motivo = regras.motivo_impossivel(atleta, atual, destino, p["valor"])
        if motivo:
            raise CarreiraJogadorInvalida(f"O negócio não pode sair agora: {motivo}")
        mercado.transferir(
            atleta, atual, destino, p["valor"],
            (p["anos"], p["salario"], contrato.valor_multa(atleta, regras.MULTA)),
        )
    else:
        destino = atual
        contrato.renovar(atleta, p["anos"], p["salario"], regras.MULTA)

    with conn:
        rotina_jogador_service.travar(conn, sim)
        _encerrar(conn, p, "aceita", hoje)
        jogador_id = jogador_repo.buscar_da_carreira(conn, sim["id"], carreira_id)["id"]
        mapa = _gravar_mundo(conn, sim, campeonato, destino)
        vida_repo.lancar(
            conn, carreira_id=carreira_id, simulacao_id=sim["id"], data=hoje.isoformat(),
            tipo="entrada", categoria=f"luvas_{p['tipo']}",
            descricao=f"Luvas: {destino.nome}",
            valor=rotina_jogador.salario_mensal(p["salario"]),
            agora=rotina_jogador_service.agora(),
        )
        if transferencia:
            carreira_repo.atualizar_clube(conn, carreira_id, destino.nome)
            transferencia_repo.inserir(
                conn, sim["id"], campeonato.rodada, jogador_id,
                mapa[atual.nome], mapa[destino.nome], p["valor"],
            )
            # quem fechou com um clube não negocia com os outros
            repo.expirar_propostas(conn, sim["id"], hoje.isoformat())
            repo.expirar_entrevistas(conn, sim["id"], hoje.isoformat())
            repo.criar_entrevista(
                conn, carreira_id=carreira_id, simulacao_id=sim["id"], tema="apresentacao",
                contexto={"clube": destino.nome, "adversario": None}, data=hoje.isoformat(),
            )
    return "aceita"


def _gravar_mundo(conn, sim, campeonato, clube):
    """Regrava elencos, caixas e o estado vivo, com o atleta em `clube`. O
    RNG do save fica como estava. Devolve {clube: id}."""
    cru = simulacao_service._serializar(
        campeonato, sim["seed"], clube.nome, clube.tatica, clube.formacao, None)
    blob = snapshot_estado(campeonato)
    blob["rng"] = json.loads(sim["estado_json"])["rng"]
    mapa = clube_repo.atualizar(conn, sim["id"], cru["clubes"])
    jogador_repo.atualizar(conn, sim["id"], mapa, cru["jogadores"])
    simulacao_repo.definir_clube(conn, sim["id"], clube.nome)
    simulacao_repo.atualizar_estado(
        conn, sim["id"], estado="em_andamento", rodada_atual=campeonato.rodada,
        estado_json=json.dumps(blob, ensure_ascii=False), campeao="",
        tatica=clube.tatica, formacao=clube.formacao, xi_preferido=None,
    )
    return mapa


def responder_entrevista(simulacao_id, entrevista_id, resposta):
    conn = conectar()
    try:
        sim = rotina_jogador_service.sim_aberta(conn, simulacao_id)
        if sim is None:
            return None
        aberta = repo.entrevista_aberta(conn, simulacao_id)
        if aberta is None or aberta["id"] != entrevista_id:
            raise CarreiraJogadorInvalida("Essa entrevista já terminou")
        escolha = entrevistas.TEMAS[aberta["tema"]]["respostas"].get(resposta)
        if escolha is None:
            raise CarreiraJogadorInvalida("Resposta desconhecida")
        _, ganho_fama, ganho_bem_estar = escolha
        campeonato = rotina_jogador_service.carregar_mundo(sim)
        _, atleta = achar_atleta(campeonato, sim["carreira_jogador_id"])
        if atleta is None:
            raise CarreiraJogadorInvalida("O atleta não está integrado a um elenco")
        atleta.fama = max(0, min(fama.FAMA_MAX, atleta.fama + ganho_fama))
        atleta.bem_estar = max(0, min(100, atleta.bem_estar + ganho_bem_estar))
        with conn:
            rotina_jogador_service.travar(conn, sim)
            hoje = rotina_jogador_service.data_de(sim).isoformat()
            if not repo.encerrar_entrevista(conn, entrevista_id, resposta, hoje):
                raise CarreiraJogadorInvalida("Essa entrevista já terminou")
            rotina_jogador_service.salvar_mundo(conn, sim, campeonato, atleta)
        return True
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# a tela
# ---------------------------------------------------------------------------

def visao(conn, sim):
    """Os blocos `propostas` e `entrevista`. O teto do clube fica de fora: é
    o que o atleta descobre negociando."""
    entrevista = repo.entrevista_aberta(conn, sim["id"])
    return {
        "propostas": [
            {**{k: p[k] for k in ("id", "tipo", "clube", "valor", "salario", "anos",
                                  "papel", "interesse", "estado")},
             "pode_negociar": p["estado"] == "aberta" and not p["negociada"],
             "recebida_fmt": calendario.formatar(
                 calendario.data_atual(sim["temporada"], 1, p["recebida_em"]))}
            for p in repo.propostas(conn, sim["id"])
        ],
        "entrevista": entrevista and {
            "id": entrevista["id"], "tema": entrevista["tema"],
            **entrevistas.montar(entrevista["tema"], json.loads(entrevista["contexto"])),
        },
    }
