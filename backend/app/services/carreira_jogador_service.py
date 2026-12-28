"""Fluxo inicial e progressão do Modo Carreira de Jogador."""

import json
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache

from app.db.conexao import conectar
from app.domain import atributos, calendario, copa, desenvolvimento_jogador, posicoes
from app.domain import diretoria, mercado_cpu, propostas_jogador, rotina_jogador
from app.domain.jogador import Jogador
from app.domain.rotina_jogador import CarreiraJogadorInvalida, achar_atleta
from app.repositories import carreira_jogador_repository as carreira_repo
from app.repositories import jogador_repository as jogador_repo
from app.repositories import simulacao_repository as simulacao_repo
from app.services import (
    oportunidade_jogador_service, rotina_jogador_service, simulacao_service, temporada_service,
)
from scripts.data_loader import MUNDO_PADRAO, carregar_campeonato, todas_as_ligas


ATRIBUTOS_LINHA = set(atributos.LINHA)
ATRIBUTOS_GOLEIRO = set(atributos.GOLEIRO)
DIAS_ENTRE_TREINOS = rotina_jogador.INTERVALO_TREINO_DIAS


def iniciar(dados):
    """Cria a identidade do atleta, assina o primeiro contrato e abre o save.

    O atleta entra no elenco escolhido como um `Jogador` normal. A identidade
    da carreira fica fora do snapshot de temporada, ligada ao jogador por ID.
    """
    funcao = posicoes.nome_atual(dados.funcao)
    setor = posicoes.SETOR.get(funcao)
    if setor is None:
        raise CarreiraJogadorInvalida("Posição principal inválida")

    campos_validos = ATRIBUTOS_GOLEIRO if setor == "Goleiro" else ATRIBUTOS_LINHA
    if set(dados.atributos) != campos_validos:
        raise CarreiraJogadorInvalida("Informe os atributos compatíveis com a posição")
    if any(valor < 40 or valor > 80 for valor in dados.atributos.values()):
        raise CarreiraJogadorInvalida("Os atributos iniciais precisam ficar entre 40 e 80")
    if dados.potencial < max(dados.atributos.values()):
        raise CarreiraJogadorInvalida("O potencial precisa alcançar todos os atributos iniciais")

    # o mundo de jogo novo (v2.7), o mesmo dos clubes que a tela mostra
    mundo = MUNDO_PADRAO
    ligas = todas_as_ligas(mundo)
    campeonato = carregar_campeonato(ligas, mundo)
    nome = dados.nome.strip()
    if len(nome) < 2:
        raise CarreiraJogadorInvalida("Informe um nome válido para o atleta")
    if nome.casefold().startswith("apif:"):   # o formato das chaves (v2.7)
        raise CarreiraJogadorInvalida("Informe um nome válido para o atleta")
    if any(nome.casefold() in (j.nome.casefold(), j.nome_exibicao.casefold())
           for j in [*campeonato.listar_jogadores(), *campeonato.livres]):
        raise CarreiraJogadorInvalida("Esse nome já existe no universo do save")
    clube = next((c for c in campeonato.clubes if c.nome == dados.clube), None)
    if clube is None:
        raise CarreiraJogadorInvalida("Clube escolhido não encontrado")

    overall = desenvolvimento_jogador.nivel_inteiro(dados.atributos, funcao)
    secundarias = [posicoes.nome_atual(p) for p in dados.secundarias if p != funcao]
    secundarias = list(dict.fromkeys(p for p in secundarias if p in posicoes.FUNCOES))
    base = atributos.calcular(nome, setor, funcao, overall)
    bonus = {chave: dados.atributos[chave] - base[chave] for chave in dados.atributos}
    salario = Jogador.salario_de_mercado(overall)
    criada_em = datetime.now(timezone.utc).isoformat()

    conn = conectar()
    try:
        with conn:
            carreira_id = carreira_repo.criar(
                conn, nome=nome, idade=dados.idade,
                nacionalidade=dados.nacionalidade.upper(),
                pe_dominante=dados.pe_dominante, posicao=setor, funcao=funcao,
                secundarias=secundarias, potencial=dados.potencial,
                clube=clube.nome, seed=dados.seed, criada_em=criada_em,
            )
    finally:
        conn.close()

    atleta = {
        "nome": nome,
        "idade": dados.idade,
        "posicao": setor,
        "funcao": funcao,
        "secundarias": secundarias,
        "overall": overall,
        "potencial": dados.potencial,
        "contrato_anos": 2,
        "multa_rescisoria": propostas_jogador.multa_do_contrato(
            Jogador(nome, dados.idade, setor, overall, potencial=dados.potencial)),
        "salario": salario,
        "atributos_bonus": bonus,
        "bem_estar": 60,
    }
    try:
        sim_id = temporada_service.iniciar(
            seed=dados.seed, clube_usuario=clube.nome,
            ligas=ligas, mundo=mundo, modo_jogo="jogador",
            carreira_jogador_id=carreira_id, jogador_personalizado=atleta,
        )
    except Exception:
        conn = conectar()
        try:
            with conn:
                carreira_repo.apagar(conn, carreira_id)
        finally:
            conn.close()
        raise
    conn = conectar()
    try:
        with conn:
            rotina_jogador_service.abrir_carteira(
                conn, carreira_id, sim_id, calendario.inicio(1).isoformat(), salario,
            )
    finally:
        conn.close()
    return {"simulacao_id": sim_id, "carreira_jogador_id": carreira_id}


# da diferença entre o nível do atleta e o do pior titular do setor
CHANCES_DE_JOGAR = ((2, "titular"), (-2, "disputa"), (-5, "rotacao"))


@lru_cache(maxsize=4)
def _titulares_por_clube(mundo):
    """[(clube, liga, {setor: nível do pior titular})], do mais forte ao mais
    fraco. As seeds de um mundo não mudam."""
    clubes = carregar_campeonato(todas_as_ligas(mundo), mundo).clubes
    setores = dict.fromkeys(posicoes.SETOR.values())
    return [
        (c.nome, c.liga, {s: mercado_cpu.pior_titular(c, s) for s in setores})
        for c in sorted(clubes, key=lambda c: (-diretoria.forca_do_elenco(c), c.nome))
    ]


def _chance_de_jogar(nivel, titular, setor):
    if titular is None:
        return "dificil"         # o desenho do clube não usa a posição
    chance = next((nome for margem, nome in CHANCES_DE_JOGAR if nivel - titular >= margem),
                  "dificil")
    # goleiro reserva quase não entra no decorrer
    return "dificil" if chance == "rotacao" and setor == "Goleiro" else chance


def oportunidades_por_clube(funcao, nivel):
    """Para o formulário: a chance estimada de jogar em cada clube e o
    sugerido, o mais forte onde ele seria titular (ou o que mais lhe dá
    espaço)."""
    setor = posicoes.SETOR.get(posicoes.nome_atual(funcao))
    if setor is None:
        raise CarreiraJogadorInvalida("Posição principal inválida")
    clubes = [
        {"clube": nome, "liga": liga, "titular": titulares[setor],
         "chance": _chance_de_jogar(nivel, titulares[setor], setor)}
        for nome, liga, titulares in _titulares_por_clube(MUNDO_PADRAO)
    ]
    sugerido = next(
        (c for c in clubes if c["chance"] == "titular"), None,
    ) or min(clubes, key=lambda c: c["titular"] if c["titular"] is not None else 100)
    return {"sugerido": sugerido["clube"], "clubes": clubes}


def _proxima_partida(sim, campeonato):
    if campeonato is None:
        return None
    clube, _ = achar_atleta(campeonato, sim["carreira_jogador_id"])
    if clube is None:
        dia = calendario.data_do_jogo(sim["temporada"], sim["rodada_atual"], False)
        return {"rodada": sim["rodada_atual"], "adversario": None, "mando": None,
                "competicao": "Sem clube",
                "data": dia.isoformat(), "data_fmt": calendario.formatar(dia)}
    adversario, mando, fase = temporada_service.proximo_confronto(
        sim, campeonato, sim["clube_usuario"]
    )
    if adversario is None:
        return None
    dia = calendario.data_do_jogo(
        sim["temporada"], sim["rodada_atual"], bool(sim["copa_pendente"])
    )
    return {"rodada": sim["rodada_atual"], "adversario": adversario, "mando": mando,
            "competicao": fase["nome"] if fase else "Liga",
            "data": dia.isoformat(), "data_fmt": calendario.formatar(dia)}


def _jogos_de_copa(conn, carreira_id):
    """Lê atuações de copa persistidas no JSON do mesmo motor de partidas."""
    temporadas = conn.execute(
        """
        SELECT s.temporada, s.estado, s.estado_json, s.copa_json,
               j.nome AS jogador_nome
        FROM simulacao s
        JOIN jogador j ON j.simulacao_id = s.id
        WHERE s.carreira_jogador_id = ? AND j.carreira_jogador_id = ?
        ORDER BY s.temporada
        """,
        (carreira_id, carreira_id),
    ).fetchall()
    por_temporada = {}
    todas = []
    for sim in temporadas:
        if sim["estado"] == "em_andamento" and sim["estado_json"]:
            dados = json.loads(sim["estado_json"]).get("copa")
        else:
            dados = json.loads(sim["copa_json"]) if sim["copa_json"] else None
        copas = copa.normalizar(dados).get("copas", []) if dados else []
        for competicao in copas:
            for fase in competicao.get("ordem", []):
                for jogo in (competicao.get("fases", {}).get(fase) or []):
                    atuacao = next((
                        a for a in jogo.get("atuacoes", [])
                        if a.get("jogador") == sim["jogador_nome"]
                    ), None)
                    if atuacao is None:
                        continue
                    mandante, visitante = jogo["mandante"], jogo["visitante"]
                    em_casa = atuacao["clube"] == mandante
                    pro = jogo.get("gols_mandante", 0) if em_casa else jogo.get("gols_visitante", 0)
                    contra = jogo.get("gols_visitante", 0) if em_casa else jogo.get("gols_mandante", 0)
                    entrou = atuacao.get("entrou_min") or 0
                    saiu = atuacao.get("saiu_min")
                    registro = {
                        "temporada": sim["temporada"],
                        "rodada": competicao.get("datas", {}).get(fase, 0),
                        "competicao": competicao.get("nome", "Copa"),
                        "adversario": visitante if em_casa else mandante,
                        "mando": "casa" if em_casa else "fora",
                        "gols_pro": pro,
                        "gols_contra": contra,
                        "resultado": "V" if pro > contra else "D" if pro < contra else "E",
                        "titular": bool(atuacao.get("titular")),
                        "posicao": atuacao.get("funcao") or atuacao.get("posicao"),
                        "entrou_min": atuacao.get("entrou_min"),
                        "saiu_min": saiu,
                        "minutos": max(0, (saiu if saiu is not None else 90) - entrou),
                        "gols": atuacao.get("gols", 0),
                        "assistencias": atuacao.get("assistencias", 0),
                        "nota": atuacao.get("nota", 0),
                        "finalizacoes": atuacao.get("finalizacoes", 0),
                        "finalizacoes_gol": atuacao.get("finalizacoes_gol", 0),
                        "passes_chave": atuacao.get("passes_chave", 0),
                        "dribles": atuacao.get("dribles", 0),
                        "desarmes": atuacao.get("desarmes", 0),
                        "interceptacoes": atuacao.get("interceptacoes", 0),
                        "lesao_rodadas": atuacao.get("lesao_rodadas", 0),
                    }
                    todas.append(registro)
                    resumo = por_temporada.setdefault(
                        sim["temporada"], {"partidas": 0, "gols": 0, "assistencias": 0}
                    )
                    resumo["partidas"] += 1
                    resumo["gols"] += registro["gols"]
                    resumo["assistencias"] += registro["assistencias"]
    return por_temporada, todas


def visao(simulacao_id):
    conn = conectar()
    try:
        sim = simulacao_repo.buscar(conn, simulacao_id)
        if sim is None or sim["modo_jogo"] != "jogador":
            return None
        perfil = carreira_repo.buscar(conn, sim["carreira_jogador_id"])
        jogador = jogador_repo.buscar_da_carreira(
            conn, simulacao_id, sim["carreira_jogador_id"]
        )
        if perfil is None or jogador is None:
            return None
        treinos = [dict(r) for r in carreira_repo.listar_treinos(conn, perfil["id"])]
        clube_nome = jogador["clube"]
        ultimo_treino = date.fromisoformat(perfil["ultimo_treino"]) if perfil["ultimo_treino"] else None
        hoje = (
            calendario.data_atual(sim["temporada"], sim["rodada_atual"], sim["data_atual"])
            if sim["estado"] == "em_andamento"
            else calendario.data_da_rodada(sim["temporada"], sim["rodadas"])
        )
        lesionado = False
        energia = 100
        rodadas_lesao = 0
        campeonato = None
        if sim["estado"] == "em_andamento":
            campeonato = rotina_jogador_service.carregar_mundo(sim)
            _, atleta = achar_atleta(campeonato, perfil["id"])
            if atleta:
                lesionado, energia = atleta.lesionado, round(atleta.energia)
                rodadas_lesao = atleta.rodadas_lesao

        bonus = json.loads(jogador["atributos_bonus"] or "{}")
        ficha = {
            "id": jogador["id"], "nome": jogador["nome"],
            "idade": jogador["idade"], "nacionalidade": perfil["nacionalidade"],
            "pe_dominante": perfil["pe_dominante"], "clube": clube_nome, "livre": bool(jogador["livre"]),
            "posicao": jogador["posicao"], "funcao": jogador["funcao"],
            "secundarias": json.loads(jogador["secundarias"] or "[]"),
            "overall": jogador["overall"], "potencial": jogador["potencial"],
            "atributos": atributos.calcular(
                jogador["nome"], jogador["posicao"], jogador["funcao"],
                jogador["overall"], bonus,
            ),
            "progresso": desenvolvimento_jogador.progresso(jogador, bonus),
            "energia": energia, "lesionado": lesionado,
            "rodadas_lesao": rodadas_lesao,
            "contrato_anos": jogador["contrato_anos"],
            "salario": jogador["salario"], "numero": jogador["numero"],
            "partidas": jogador["partidas"], "gols": jogador["gols"],
            "assistencias": jogador["assistencias"],
            "nota_media": jogador["nota_media"],
            "fama": jogador["fama"] or 0,
            "bem_estar": perfil["bem_estar"],
        }
        log = simulacao_service.game_log_jogador(simulacao_id, jogador["id"])
        copas_por_temporada, jogos_copa = _jogos_de_copa(conn, perfil["id"])
        jogos_liga = [
            {"temporada": sim["temporada"], "competicao": "Liga", **jogo}
            for jogo in (log["jogos"] if log else [])
        ]
        partidas = [
            *jogos_liga,
            *(j for j in jogos_copa if j["temporada"] == sim["temporada"]),
        ]
        partidas.sort(
            key=lambda p: (p["rodada"], p["competicao"] != "Liga"), reverse=True
        )
        partidas = partidas[:5]
        temporadas = [dict(r) for r in conn.execute(
            """
            SELECT s.temporada, s.id AS simulacao_id, s.estado,
                   c.nome AS clube, j.overall, j.partidas, j.gols,
                   j.assistencias, j.nota_media, j.livre,
                   (SELECT e.para_clube FROM emprestimo e WHERE e.jogador_id = j.id
                    ORDER BY e.id DESC LIMIT 1) AS emprestado_ao
            FROM jogador j
            JOIN simulacao s ON s.id = j.simulacao_id
            JOIN clube c ON c.id = j.clube_id
            WHERE j.carreira_jogador_id = ?
            ORDER BY s.temporada
            """,
            (perfil["id"],),
        )]
        for linha in temporadas:
            extra = copas_por_temporada.get(linha["temporada"], {})
            for campo in ("partidas", "gols", "assistencias"):
                linha[campo] += extra.get(campo, 0)
        extra_atual = copas_por_temporada.get(sim["temporada"], {})
        ficha["partidas"] += extra_atual.get("partidas", 0)
        ficha["gols"] += extra_atual.get("gols", 0)
        ficha["assistencias"] += extra_atual.get("assistencias", 0)
        totais = {
            "temporadas": len(temporadas),
            "partidas": sum(r["partidas"] for r in temporadas),
            "gols": sum(r["gols"] for r in temporadas),
            "assistencias": sum(r["assistencias"] for r in temporadas),
        }
        sucessora = conn.execute(
            "SELECT 1 FROM simulacao WHERE carreira_jogador_id = ? AND temporada > ? LIMIT 1",
            (perfil["id"], sim["temporada"]),
        ).fetchone()
        disponivel = (
            sim["estado"] == "em_andamento" and not lesionado and energia >= rotina_jogador.ENERGIA_MINIMA_ESFORCO
            and (ultimo_treino is None or hoje - ultimo_treino >= timedelta(days=DIAS_ENTRE_TREINOS))
        )
        return {
            "simulacao_id": simulacao_id,
            "carreira_jogador_id": perfil["id"],
            "carreira_estado": perfil["estado"],
            "pode_continuar": (
                sim["estado"] == "concluida" and perfil["estado"] == "ativo"
                and sucessora is None
            ),
            "totais_carreira": totais,
            "historico_temporadas": temporadas,
            "temporada": sim["temporada"], "estado": sim["estado"],
            "data": hoje.isoformat(), "jogador": ficha,
            "proxima_partida": _proxima_partida(sim, campeonato),
            "treino_disponivel": disponivel,
            "proximo_treino_em": (
                (ultimo_treino + timedelta(days=DIAS_ENTRE_TREINOS)).isoformat()
                if ultimo_treino else hoje.isoformat()
            ),
            "historico_treinos": treinos,
            "partidas_recentes": partidas,
            "rotina": rotina_jogador_service.visao(conn, sim, campeonato),
            **oportunidade_jogador_service.visao(conn, sim, campeonato, perfil),
        }
    finally:
        conn.close()


def treinar(simulacao_id, foco):
    conn = conectar()
    try:
        sim = simulacao_repo.buscar(conn, simulacao_id)
        if sim is None:
            return None
        if sim["modo_jogo"] != "jogador":
            raise CarreiraJogadorInvalida("Este save não é uma carreira de jogador")
        if sim["estado"] != "em_andamento":
            raise CarreiraJogadorInvalida("A temporada já terminou")
        carreira_id = sim["carreira_jogador_id"]
        perfil = carreira_repo.buscar(conn, carreira_id)
        if perfil is None:
            raise CarreiraJogadorInvalida("Perfil do atleta não encontrado")

        hoje = calendario.data_atual(sim["temporada"], sim["rodada_atual"], sim["data_atual"])
        ultimo = date.fromisoformat(perfil["ultimo_treino"]) if perfil["ultimo_treino"] else None
        if ultimo and hoje - ultimo < timedelta(days=DIAS_ENTRE_TREINOS):
            raise CarreiraJogadorInvalida("O próximo treino individual ainda não está disponível")

        campeonato = rotina_jogador_service.carregar_mundo(sim)
        _, atleta = achar_atleta(campeonato, carreira_id)
        if atleta is None:
            raise CarreiraJogadorInvalida("O atleta não está integrado a um elenco")
        try:
            treino = rotina_jogador.aplicar_treino_individual(atleta, foco)
        except ValueError as exc:
            raise CarreiraJogadorInvalida(str(exc)) from exc
        jogador = jogador_repo.buscar_da_carreira(conn, simulacao_id, carreira_id)

        with conn:
            rotina_jogador_service.travar(conn, sim)
            rotina_jogador_service.registrar_treino(
                conn, sim, jogador["id"], hoje.isoformat(), treino)
            rotina_jogador_service.salvar_mundo(conn, sim, campeonato, atleta)
        return visao(simulacao_id)
    finally:
        conn.close()
