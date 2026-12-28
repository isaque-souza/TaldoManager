"""Propostas de contrato e entrevistas do atleta, ligadas ao mercado e às
partidas do save.

Chegam junto com a rodada (`depois_da_rodada`) e com a temporada nova
(`abrir_temporada`), na transação de quem as joga. Transferência fechada
aqui é uma transferência do jogo: move o atleta de elenco, paga o vendedor e
entra no histórico do mercado.
"""

import json

from app.db.conexao import conectar
from app.domain import calendario, contrato, emprestimo
from app.domain import entrevistas_jogador as entrevistas
from app.domain import fama, mercado, propostas_jogador as regras
from app.domain import rotina_jogador
from app.domain.rotina_jogador import CarreiraJogadorInvalida, achar_atleta
from app.domain.temporada import snapshot_estado
from app.repositories import carreira_jogador_repository as carreira_repo
from app.repositories import clube_repository as clube_repo
from app.repositories import emprestimo_repository as emprestimo_repo
from app.repositories import jogador_repository as jogador_repo
from app.repositories import oportunidade_jogador_repository as repo
from app.repositories import simulacao_repository as simulacao_repo
from app.repositories import transferencia_repository as transferencia_repo
from app.repositories import vida_jogador_repository as vida_repo
from app.services import rotina_jogador_service, simulacao_service

# o preço de pedir para sair
CUSTO_FAMA = 2
CUSTO_BEM_ESTAR = 5


# ---------------------------------------------------------------------------
# o que chega
# ---------------------------------------------------------------------------

def _da_rodada(campeonato, clube, atleta, perfil, temporada, momento, recusou_renovar=False):
    """As propostas que chegam antes da rodada atual do campeonato."""
    rodada = campeonato.rodada
    janela = mercado.janela_aberta(rodada)
    rng = regras.semente(perfil, temporada, rodada)
    if clube is None:
        return regras.de_livre(
            atleta, campeonato.clubes, rng, 1.0 if janela else regras.CHANCE_LIVRE)
    if not janela:
        return []
    propostas = regras.de_transferencia(
        atleta, clube, campeonato.clubes, rng, momento,
        recusou_renovar or bool(atleta.a_venda))
    if perfil["quer_emprestimo"]:
        propostas += regras.de_emprestimo(
            atleta, clube, campeonato.clubes, rodada, len(campeonato.calendario),
            perfil["quer_emprestimo"], rng)
    if rodada > 1:
        # na virada o contrato acabou de ser resolvido: renovar é no meio
        renovacao = regras.de_renovacao(atleta, clube, rng)
        if renovacao:
            propostas.insert(0, renovacao)
    return propostas


def _momento(conn, sim, campeonato, atleta):
    return regras.Momento(
        atleta.partidas, atleta.nota_media(),
        repo.minutos_na_temporada(conn, sim["id"]), campeonato.rodada - 1)


def planejar_rodada(conn, sim, campeonato, atuacoes, adversario, podia_jogar, voltou,
                    concluida):
    """Depois do jogo, em memória: o que a rodada trouxe para o atleta.
    `adversario`: None se o clube folgou ou ele está livre; `voltou`: o
    empréstimo dele acabou agora."""
    carreira_id = sim["carreira_jogador_id"]
    clube, atleta = achar_atleta(campeonato, carreira_id)
    if atleta is None or concluida:
        return {"propostas": [], "tema": None, "rodada": None}
    propostas = _da_rodada(
        campeonato, clube, atleta, carreira_repo.buscar(conn, carreira_id),
        sim["temporada"], _momento(conn, sim, campeonato, atleta),
    )
    atuacao = next((a for a in atuacoes if a["jogador"] == atleta.nome), None)
    tema = "volta" if voltou else entrevistas.tema_apos_jogo(
        atuacao, any(p.tipo == regras.TRANSFERENCIA for p in propostas),
        entrevistas.semente(carreira_id, sim["temporada"], campeonato.rodada),
        houve_jogo=adversario is not None, podia_jogar=podia_jogar,
    )
    return {"propostas": propostas, "tema": tema, "rodada": campeonato.rodada,
            "contexto": {"clube": clube.nome if clube else sim["clube_usuario"],
                         "adversario": adversario}}


def gravar_rodada(conn, sim, plano, dia, concluida):
    """Na transação da rodada: o que não foi respondido cai, o novo entra."""
    data = dia.isoformat()
    repo.expirar_entrevistas(conn, sim["id"], data)
    # as de outros clubes valem até o próximo jogo; a renovação, até o fim
    # da temporada
    repo.expirar_propostas(conn, sim["id"], data, None if concluida else regras.RENOVACAO)
    _guardar(conn, sim["carreira_jogador_id"], sim["id"], plano["rodada"],
             plano["propostas"], data)
    if plano["tema"]:
        repo.criar_entrevista(conn, carreira_id=sim["carreira_jogador_id"],
                              simulacao_id=sim["id"], tema=plano["tema"],
                              contexto=plano["contexto"], data=data)


def _guardar(conn, carreira_id, simulacao_id, rodada, propostas, data):
    for p in propostas:
        repo.criar_proposta(conn, carreira_id=carreira_id, simulacao_id=simulacao_id,
                            rodada=rodada, proposta=p, data=data)


def planejar_temporada(conn, sim, campeonato, atleta, clube, temporada, final):
    """A janela da pré-temporada. `clube` None: ele começa livre. `final`: a
    linha do atleta na temporada que acabou, cujos números atraem (ou não)
    os interessados."""
    carreira_id = sim["carreira_jogador_id"]
    return _da_rodada(
        campeonato, clube, atleta, carreira_repo.buscar(conn, carreira_id), temporada,
        regras.Momento(final["partidas"], final["nota_media"],
                       repo.minutos_na_temporada(conn, sim["id"]), sim["rodadas"]),
        final["contrato_anos"] <= 1 and repo.recusou_renovar(conn, sim["id"]),
    )


def abrir_temporada(conn, carreira_id, nova_id, propostas, clube, dia):
    _guardar(conn, carreira_id, nova_id, 1, propostas, dia.isoformat())
    if clube is None or propostas:
        repo.criar_entrevista(
            conn, carreira_id=carreira_id, simulacao_id=nova_id,
            tema="sondagem" if clube else "livre",
            contexto={"clube": clube.nome if clube else "", "adversario": None},
            data=dia.isoformat())


# ---------------------------------------------------------------------------
# pedir
# ---------------------------------------------------------------------------

def _motivo_nao_pede(tipo, clube, atleta):
    """Por que o atleta não pode fazer o pedido (None = pode)."""
    if clube is None:
        return "Você está sem clube"
    if atleta.emprestimo:
        return f"Você está emprestado pelo {atleta.emprestimo['de']}"
    if tipo == regras.EMPRESTIMO:
        if mercado.seria_titular(clube, atleta):
            return "Você é titular: o clube não empresta"
        return emprestimo.motivo_nao_cede(atleta, clube)
    return None


def pedir(simulacao_id, tipo, duracao=None, desfazer=False):
    """O atleta pede para sair (`transferencia`) ou para ser emprestado, ou
    desfaz o pedido. Vale até ser atendido; com a janela aberta, os clubes
    respondem na hora. None se o save não existe."""
    conn = conectar()
    try:
        sim = rotina_jogador_service.sim_aberta(conn, simulacao_id)
        if sim is None:
            return None
        if tipo not in (regras.TRANSFERENCIA, regras.EMPRESTIMO):
            raise CarreiraJogadorInvalida("Pedido desconhecido")
        carreira_id = sim["carreira_jogador_id"]
        campeonato = rotina_jogador_service.carregar_mundo(sim)
        clube, atleta = achar_atleta(campeonato, carreira_id)
        if atleta is None:
            raise CarreiraJogadorInvalida("O atleta não está integrado a um elenco")
        saida = tipo == regras.TRANSFERENCIA
        atual = (bool(atleta.a_venda) if saida
                 else carreira_repo.buscar(conn, carreira_id)["quer_emprestimo"] is not None)
        if atual != desfazer:
            raise CarreiraJogadorInvalida(
                "Não há pedido para desfazer" if desfazer else "Esse pedido já foi feito")
        if not desfazer:
            motivo = _motivo_nao_pede(tipo, clube, atleta)
            if motivo:
                raise CarreiraJogadorInvalida(motivo)
            if not saida and duracao not in emprestimo.DURACOES:
                raise CarreiraJogadorInvalida("Escolha até a virada do turno ou a temporada")

        resultado, propostas = "pedido_desfeito", []
        if saida:
            atleta.a_venda = not desfazer
        if not desfazer:
            resultado = "emprestimo_pedido"
            if saida:
                resultado = ("saida_aceita" if regras.aceita_desconto(atleta, clube)
                             else "saida_dificil")
                # pedir para sair pesa: a torcida cobra e a cabeça também
                atleta.fama = max(0, atleta.fama - CUSTO_FAMA)
                atleta.bem_estar = max(0, atleta.bem_estar - CUSTO_BEM_ESTAR)
            propostas = _resposta_na_hora(conn, sim, campeonato, clube, atleta, tipo, duracao)

        hoje = rotina_jogador_service.data_de(sim).isoformat()
        with conn:
            rotina_jogador_service.travar(conn, sim)
            if saida:
                rotina_jogador_service.salvar_mundo(conn, sim, campeonato, atleta)
            else:
                carreira_repo.pedir_emprestimo(conn, carreira_id, None if desfazer else duracao)
            _guardar(conn, carreira_id, simulacao_id, campeonato.rodada, propostas, hoje)
            aberta = repo.entrevista_aberta(conn, simulacao_id)
            if saida and (not desfazer or (aberta and aberta["tema"] == "pedido_saida")):
                repo.expirar_entrevistas(conn, simulacao_id, hoje)
            if saida and not desfazer:
                repo.criar_entrevista(
                    conn, carreira_id=carreira_id, simulacao_id=simulacao_id,
                    tema="pedido_saida",
                    contexto={"clube": clube.nome, "adversario": None}, data=hoje)
        return resultado
    finally:
        conn.close()


def _resposta_na_hora(conn, sim, campeonato, clube, atleta, tipo, duracao):
    """Com a janela aberta, uma leva por rodada: refazer o pedido não sorteia
    de novo."""
    rodada = campeonato.rodada
    if not mercado.janela_aberta(rodada) or repo.houve_na_rodada(conn, sim["id"], rodada, tipo):
        return []
    perfil = carreira_repo.buscar(conn, sim["carreira_jogador_id"])
    rng = regras.semente(perfil, sim["temporada"], f"{rodada}:{tipo}")
    if tipo == regras.TRANSFERENCIA:
        return regras.de_transferencia(atleta, clube, campeonato.clubes, rng,
                                       _momento(conn, sim, campeonato, atleta), True)
    return regras.de_emprestimo(atleta, clube, campeonato.clubes, rodada,
                                len(campeonato.calendario), duracao, rng)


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
    if p["tipo"] == regras.EMPRESTIMO:
        raise CarreiraJogadorInvalida("No empréstimo, o salário é o do seu contrato")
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
    tipo = p["tipo"]
    if tipo != regras.RENOVACAO and sim["copa_pendente"]:
        raise CarreiraJogadorInvalida("Jogue antes a partida da copa que está marcada")
    carreira_id = sim["carreira_jogador_id"]
    campeonato = rotina_jogador_service.carregar_mundo(sim)
    atual, atleta = achar_atleta(campeonato, carreira_id)
    if atleta is None or (atual is None) != (tipo == regras.LIVRE):
        raise CarreiraJogadorInvalida("Essa proposta não vale mais para a sua situação")
    destino = atual if tipo == regras.RENOVACAO else next(
        (c for c in campeonato.clubes if c.nome == p["clube"]), None)
    if destino is None:
        raise CarreiraJogadorInvalida("Esse clube não está mais no campeonato")
    if (tipo in (regras.TRANSFERENCIA, regras.EMPRESTIMO)
            and not mercado.janela_aberta(campeonato.rodada)):
        raise CarreiraJogadorInvalida("A janela de transferências está fechada")
    volta = _mudar(campeonato, atleta, atual, destino, p)

    with conn:
        rotina_jogador_service.travar(conn, sim)
        _encerrar(conn, p, "aceita", hoje)
        jogador_id = jogador_repo.buscar_da_carreira(conn, sim["id"], carreira_id)["id"]
        if tipo == regras.EMPRESTIMO:
            atleta.emprestimo["id"] = emprestimo_repo.inserir(
                conn, sim["id"], campeonato.rodada, jogador_id, atleta.nome,
                atual.nome, destino.nome, p["duracao"], volta, p["parte_salario"], p["valor"],
            )
        mapa = _gravar_mundo(conn, sim, campeonato, destino)
        if tipo != regras.EMPRESTIMO:   # emprestado, o contrato é o mesmo
            vida_repo.lancar(
                conn, carreira_id=carreira_id, simulacao_id=sim["id"],
                data=hoje.isoformat(), tipo="entrada", categoria=f"luvas_{tipo}",
                descricao=f"Luvas: {destino.nome}",
                # livre, as luvas que o clube paga são dele
                valor=(p["valor"] if tipo == regras.LIVRE
                       else rotina_jogador.salario_mensal(p["salario"])),
                agora=rotina_jogador_service.agora(),
            )
        if tipo != regras.RENOVACAO:
            carreira_repo.atualizar_clube(conn, carreira_id, destino.nome)
            carreira_repo.pedir_emprestimo(conn, carreira_id, None)
            transferencia_repo.inserir(
                conn, sim["id"], campeonato.rodada, jogador_id,
                mapa[atual.nome] if atual else None, mapa[destino.nome], p["valor"], tipo,
            )
            # quem fechou com um clube não negocia com os outros
            repo.expirar_propostas(conn, sim["id"], hoje.isoformat())
            repo.expirar_entrevistas(conn, sim["id"], hoje.isoformat())
            repo.criar_entrevista(
                conn, carreira_id=carreira_id, simulacao_id=sim["id"], tema="apresentacao",
                contexto={"clube": destino.nome, "adversario": None}, data=hoje.isoformat(),
            )
    return "emprestado" if tipo == regras.EMPRESTIMO else "aceita"


def _mudar(campeonato, atleta, atual, destino, p):
    """Aplica a proposta em memória. Devolve a rodada da volta, no empréstimo."""
    tipo = p["tipo"]
    termos = (p["anos"], p["salario"], contrato.valor_multa(atleta, regras.MULTA))
    try:
        if tipo == regras.RENOVACAO:
            contrato.renovar(atleta, p["anos"], p["salario"], regras.MULTA)
            atleta.a_venda = False   # quem renova desistiu de sair
        elif tipo == regras.LIVRE:
            mercado.contratar_livre(atleta, campeonato.livres, destino, termos)
        elif tipo == regras.EMPRESTIMO:
            volta = emprestimo.volta(p["duracao"], len(campeonato.calendario))
            emprestimo.emprestar(
                atleta, atual, destino, volta, p["parte_salario"], p["valor"])
            return volta
        else:
            motivo = regras.motivo_impossivel(atleta, atual, destino, p["valor"])
            if motivo:
                raise mercado.TransferenciaInvalida(motivo)
            mercado.transferir(atleta, atual, destino, p["valor"], termos)
    except mercado.TransferenciaInvalida as exc:
        raise CarreiraJogadorInvalida(f"O negócio não pode sair agora: {exc}") from exc
    return None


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

def _situacao(campeonato, perfil):
    """O vínculo do atleta e o que ele pode pedir."""
    clube, atleta = (achar_atleta(campeonato, perfil["id"]) if campeonato else (None, None))
    if atleta is None:
        return None
    acordo = atleta.emprestimo
    return {
        "livre": clube is None,
        "emprestado_por": acordo and acordo["de"],
        "volta_na_rodada": acordo and acordo["volta"],
        "volta_no_fim": bool(acordo) and acordo["volta"] > len(campeonato.calendario),
        "pediu_saida": bool(atleta.a_venda),
        "pediu_emprestimo": perfil["quer_emprestimo"],
        "motivo_saida": _motivo_nao_pede(regras.TRANSFERENCIA, clube, atleta),
        "motivo_emprestimo": _motivo_nao_pede(regras.EMPRESTIMO, clube, atleta),
        "custo_saida": {"fama": -CUSTO_FAMA, "bem_estar": -CUSTO_BEM_ESTAR},
        "janela_aberta": mercado.janela_aberta(campeonato.rodada),
    }


def visao(conn, sim, campeonato, perfil):
    """Os blocos `situacao` (None com a temporada encerrada), `propostas` e `entrevista`. O teto do clube fica de fora: é
    o que o atleta descobre negociando."""
    entrevista = repo.entrevista_aberta(conn, sim["id"])
    return {
        "situacao": _situacao(campeonato, perfil),
        "propostas": [
            {**{k: p[k] for k in ("id", "tipo", "clube", "valor", "salario", "anos",
                                  "papel", "interesse", "estado", "duracao",
                                  "parte_salario")},
             "pode_negociar": (
                 p["estado"] == "aberta" and not p["negociada"]
                 and p["tipo"] != regras.EMPRESTIMO),
             "recebida_fmt": calendario.formatar(
                 calendario.data_atual(sim["temporada"], 1, p["recebida_em"]))}
            for p in repo.propostas(conn, sim["id"])
        ],
        "entrevista": entrevista and {
            "id": entrevista["id"], "tema": entrevista["tema"],
            **entrevistas.montar(entrevista["tema"], json.loads(entrevista["contexto"])),
        },
    }
