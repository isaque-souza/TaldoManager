"""Continuidade sazonal do Modo Carreira de Jogador."""

import json
import random
from datetime import datetime, timezone

from app.db.conexao import conectar
from app.domain import calendario, carreira as carreira_domain, copa, divisoes
from app.domain import desenvolvimento_jogador, propostas_jogador
from app.domain import financas, livres as livres_domain, mercado, mercado_cpu, vontade
from app.domain.campeonato import semente_do_calendario
from app.domain.temporada import restaurar_livres, snapshot_estado
from app.repositories import carreira_jogador_repository as carreira_repo
from app.repositories import clube_repository as clube_repo
from app.repositories import jogador_repository as jogador_repo
from app.repositories import oportunidade_jogador_repository as oportunidade_repo
from app.repositories import simulacao_repository as simulacao_repo
from app.domain.rotina_jogador import CarreiraJogadorInvalida, achar_atleta
from app.services import (
    oportunidade_jogador_service, rotina_jogador_service, simulacao_service,
)
from scripts.data_loader import (
    LIGA_PADRAO, carregar_campeonato, ligas_do_save, mundo_do_save, todas_as_ligas,
)


def proxima_temporada(simulacao_id):
    """Abre a próxima temporada do mesmo atleta no universo compartilhado."""
    conn = conectar()
    try:
        sim = simulacao_repo.buscar(conn, simulacao_id)
        if sim is None:
            return None
        if sim["modo_jogo"] != "jogador":
            raise CarreiraJogadorInvalida("Este save não é uma carreira de jogador")
        if sim["estado"] != "concluida":
            raise CarreiraJogadorInvalida("A temporada ainda está em andamento")
        carreira_id = sim["carreira_jogador_id"]
        perfil = carreira_repo.buscar(conn, carreira_id)
        if perfil is None:
            raise CarreiraJogadorInvalida("Perfil do atleta não encontrado")
        if perfil["estado"] != "ativo":
            raise CarreiraJogadorInvalida("A carreira deste atleta já foi encerrada")
        existe = conn.execute(
            "SELECT id FROM simulacao WHERE carreira_jogador_id = ? AND temporada = ?",
            (carreira_id, sim["temporada"] + 1),
        ).fetchone()
        if existe:
            raise CarreiraJogadorInvalida("Esta temporada já foi continuada")

        temporada = sim["temporada"] + 1
        seed = carreira_domain.seed_da_temporada(perfil["seed"], temporada)
        # a carreira fica no mundo em que nasceu (v2.7)
        mundo = mundo_do_save(sim)
        ligas = divisoes.do_save_na_virada(ligas_do_save(sim), todas_as_ligas(mundo))
        clubes_finais = [dict(r) for r in clube_repo.listar_por_simulacao(conn, simulacao_id)]
        jogadores_finais = [dict(r) for r in jogador_repo.listar_por_simulacao(
            conn, simulacao_id, com_livres=False
        )]
        livres_finais = (
            restaurar_livres(json.loads(sim["livres_json"]))
            if sim["livres_json"] else None
        )

        if seed is not None:
            random.seed(seed)
        else:
            random.seed()
        campeonato = carregar_campeonato(ligas, mundo)
        campeonato.economia = financas.economia_do_save(sim)
        subidas = divisoes.acesso_e_rebaixamento(clubes_finais)
        carreira_domain.preparar_nova_temporada(
            campeonato, clubes_finais, jogadores_finais, livres_finais, subidas,
        )
        for clube in campeonato.clubes:
            clube.liga = subidas.get(clube.nome, clube.liga)
        campeonato.reorganizar_ligas()
        # sem clube, ele não está nos elencos finais, mas o que jogou conta
        final = jogador_repo.buscar_da_carreira(conn, simulacao_id, carreira_id)
        _, atleta = achar_atleta(campeonato, carreira_id)
        antes = atleta and (atleta.idade, atleta.overall, atleta.potencial)
        carreira_domain.envelhecer(campeonato, [*jogadores_finais, dict(final)], random)
        # o ano dele já aconteceu rodada a rodada
        if atleta:
            desenvolvimento_jogador.virar_ano(atleta, *antes)
        vontade.virada(campeonato)
        carreira_domain.aposentar(campeonato, random)

        clube_antes = perfil["clube_atual"] or sim["clube_usuario"]
        clube_jogador, atleta = achar_atleta(campeonato, carreira_id)
        if atleta is None:
            dia_fim = calendario.data_da_rodada(sim["temporada"], sim["rodadas"]).isoformat()
            with conn:
                carreira_repo.aposentar(conn, carreira_id, dia_fim, clube_antes)
            return {
                "aposentado": True, "simulacao_id": simulacao_id,
                "carreira_jogador_id": carreira_id,
            }

        ultimo_clube = clube_jogador or next(
            c for c in campeonato.clubes if c.nome == clube_antes)
        salario_antes = atleta.salario if clube_jogador else 0
        # Quem recusou renovar ou pediu para sair cumpre o contrato e fica
        # livre; os outros renovam sozinhos. A saída que deixaria o clube
        # abaixo do elenco mínimo espera um ano, como no Manager.
        saida = clube_jogador and atleta.contrato_anos <= 1 and (
            atleta.a_venda or oportunidade_repo.recusou_renovar(conn, simulacao_id))
        if saida and mercado.motivo_saida_bloqueada(clube_jogador, atleta) is None:
            mercado.tirar_do_elenco(clube_jogador, atleta)
            livres_domain.ficar_livre(atleta)
            clube_jogador = None
        elif clube_jogador and atleta.contrato_anos <= 1:
            propostas_jogador.renovar_sozinho(atleta)
        # livre, ele escolhe onde assinar: a CPU não o contrata nem o corta
        campeonato.livres = [j for j in campeonato.livres if j is not atleta]
        carreira_domain.resolver_contratos(campeonato, None)
        livres_domain.cpu_contrata(campeonato, None, random)
        nomes_historicos = {
            r["nome"] for r in conn.execute(
                """
                SELECT DISTINCT j.nome FROM jogador j
                JOIN simulacao s ON s.id = j.simulacao_id
                WHERE s.carreira_jogador_id = ?
                """,
                (carreira_id,),
            )
        }
        nomes_historicos.update(
            j.nome for c in campeonato.clubes for j in c.jogadores
        )
        nomes_historicos.update(j.nome for j in campeonato.livres)
        livres_domain.completar(campeonato, nomes_historicos, random)
        if clube_jogador is None:
            campeonato.livres.append(atleta)
        # o mercado do clube dele fica fora da CPU: trocar de clube é escolha
        # do usuário

        campeonato.sortear_calendario(semente_do_calendario(perfil["seed"], temporada))
        campeonato.iniciar_copa(copa.classificados_pela_tabela(clubes_finais))
        mercado_cpu.negociar(
            campeonato.clubes, clube_jogador and clube_jogador.nome,
            mercado_cpu.semente(seed, temporada, 1),
        )
        propostas = oportunidade_jogador_service.planejar_temporada(
            conn, sim, campeonato, atleta, clube_jogador, temporada,
            final,
        )
        cru = simulacao_service._serializar(
            campeonato, seed, ultimo_clube.nome, ultimo_clube.tatica,
            ultimo_clube.formacao, None,
        )
        agora = datetime.now(timezone.utc).isoformat()
        with conn:
            nova_id = simulacao_repo.criar(
                conn, seed=seed, campeao="", rodadas=len(campeonato.calendario),
                criada_em=agora, clube_usuario=ultimo_clube.nome,
                tatica=ultimo_clube.tatica, formacao=ultimo_clube.formacao,
                estado="em_andamento", rodada_atual=1,
                estado_json=json.dumps(snapshot_estado(campeonato), ensure_ascii=False),
                carreira_jogador_id=carreira_id, temporada=temporada,
                data_atual=calendario.inicio(temporada).isoformat(),
                ligas=(list(ligas) if tuple(ligas) != LIGA_PADRAO else None),
                mundo=mundo,
                modo_jogo="jogador",
            )
            mapa = clube_repo.inserir(conn, nova_id, cru["clubes"])
            jogador_repo.inserir(conn, nova_id, mapa, cru["jogadores"])
            if clube_jogador is None:
                jogador_repo.inserir_livre(
                    conn, nova_id, mapa,
                    simulacao_service._serializar_jogador(atleta, ultimo_clube.nome))
            carreira_repo.atualizar_clube(conn, carreira_id, ultimo_clube.nome)
            # as férias pagam pelo contrato da temporada que acabou
            rotina_jogador_service.virar_temporada(
                conn, sim, nova_id, calendario.inicio(temporada), salario_antes,
            )
            oportunidade_jogador_service.abrir_temporada(
                conn, carreira_id, nova_id, propostas, clube_jogador,
                calendario.inicio(temporada),
            )
        return {
            "aposentado": False, "simulacao_id": nova_id,
            "carreira_jogador_id": carreira_id, "temporada": temporada,
        }
    finally:
        conn.close()
