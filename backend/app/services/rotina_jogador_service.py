"""Rotina pessoal do atleta ligada ao calendário do save.

Não existe um segundo calendário: a agenda usa `simulacao.data_atual` e as
datas de `app.domain.calendario`. Quem anda com os dias
(`calendario_service` e `temporada_service`) chama `planejar`, que aplica a
rotina no atleta em memória, e `gravar`, dentro da mesma transação em que a
data muda. Assim cada dia vale uma vez só.
"""

import json
import random
from datetime import date, datetime, timedelta, timezone

from app.db.conexao import conectar
from app.domain import calendario, rotina_jogador as regras
from app.domain.rotina_jogador import CarreiraJogadorInvalida
from app.domain.temporada import restaurar_estado, snapshot_estado
from app.repositories import carreira_jogador_repository as carreira_repo
from app.repositories import jogador_repository as jogador_repo
from app.repositories import simulacao_repository as simulacao_repo
from app.repositories import vida_jogador_repository as vida_repo
from scripts.data_loader import carregar_campeonato_do_save


def agora():
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# o estado vivo do save
# ---------------------------------------------------------------------------

def carregar_mundo(sim):
    """O campeonato do save, sem mexer no RNG do processo."""
    estado_rng = random.getstate()
    try:
        campeonato = carregar_campeonato_do_save(sim)
        restaurar_estado(campeonato, json.loads(sim["estado_json"]))
    finally:
        random.setstate(estado_rng)
    return campeonato


def travar(conn, sim):
    """Primeira escrita da transação: garante que o save não andou desde a
    leitura (dois cliques, duas abas). Senão a rotina valeria duas vezes ou
    o estado mais novo seria sobrescrito."""
    cur = conn.execute(
        """
        UPDATE simulacao SET data_atual = data_atual
        WHERE id = ? AND estado = 'em_andamento' AND rodada_atual IS ?
          AND data_atual IS ? AND copa_pendente IS ? AND estado_json IS ?
        """,
        (sim["id"], sim["rodada_atual"], sim["data_atual"],
         sim["copa_pendente"], sim["estado_json"]),
    )
    if cur.rowcount != 1:
        raise CarreiraJogadorInvalida("O save mudou em outra aba: atualize e tente de novo")


def salvar_atleta(conn, sim, atleta):
    """A linha do atleta. Na rodada, quem tem clube já vai com o elenco."""
    conn.execute(
        """
        UPDATE jogador SET atributos_bonus = ?, bem_estar = ?, fama = ?,
               a_venda = ?, overall = ?, potencial = ?, valor_mercado = ?
        WHERE simulacao_id = ? AND carreira_jogador_id = ?
        """,
        (json.dumps(atleta.atributos_bonus, ensure_ascii=False),
         atleta.bem_estar, atleta.fama, int(bool(atleta.a_venda)),
         atleta.overall, atleta.potencial, atleta.valor_mercado(),
         sim["id"], atleta.carreira_jogador_id),
    )


def salvar_mundo(conn, sim, campeonato, atleta):
    """Grava o atleta e o estado vivo fora de uma rodada. O RNG do save fica
    como estava: a rotina não sorteia nada."""
    blob = snapshot_estado(campeonato)
    blob["rng"] = json.loads(sim["estado_json"])["rng"]
    salvar_atleta(conn, sim, atleta)
    carreira_repo.definir_bem_estar(conn, atleta.carreira_jogador_id, atleta.bem_estar)
    simulacao_repo.atualizar_estado(
        conn, sim["id"], estado=sim["estado"], rodada_atual=sim["rodada_atual"],
        estado_json=json.dumps(blob, ensure_ascii=False), campeao=sim["campeao"],
        tatica=sim["tatica"], formacao=sim["formacao"],
        xi_preferido=sim["xi_preferido"],
    )


# ---------------------------------------------------------------------------
# passar os dias
# ---------------------------------------------------------------------------

def data_de(sim):
    return calendario.data_atual(sim["temporada"], sim["rodada_atual"], sim["data_atual"])


def _dia_do_jogo(sim):
    return calendario.data_do_jogo(
        sim["temporada"], sim["rodada_atual"], bool(sim["copa_pendente"])
    )


def _dias_de_salario(depois_de, ate):
    dias = (ate - depois_de).days
    return [d for d in (depois_de + timedelta(days=k) for k in range(1, dias + 1))
            if d.day == 1]


def planejar(conn, sim, ate, campeonato=None, antes_do_jogo=False):
    """Aplica no atleta, em memória, o que acontece do dia do save até `ate`
    e devolve o plano para `gravar` (nada é escrito aqui).

    Os dias antes de `ate` fecham por inteiro. Do dia `ate` só entra, com
    `antes_do_jogo`, o que começa antes do apito. O salário cai no dia 1º e
    o bem-estar é revisto às segundas, uma vez, quando o dia chega."""
    carreira_id = sim["carreira_jogador_id"]
    hoje = data_de(sim)
    apito = 0
    if antes_do_jogo:
        apito = (regras.JOGO_COPA if sim["copa_pendente"] else regras.JOGO_LIGA)[0]
    pendentes = [
        a for a in vida_repo.atividades_pendentes(conn, carreira_id, ate.isoformat())
        if a["data"] < ate.isoformat() or a["inicio_minuto"] < apito
    ]
    dias = [hoje + timedelta(days=k) for k in range(1, (ate - hoje).days + 1)]
    segundas = [d for d in dias if d.weekday() == regras.SEGUNDA]
    plano = {
        "encerradas": [], "lancamentos": [], "treinos": [],
        "campeonato": None, "atleta": None,
    }

    linha = jogador_repo.buscar_da_carreira(conn, sim["id"], carreira_id)
    salario = regras.salario_mensal(linha["salario"]) if linha and not linha["livre"] else 0
    entradas = [
        d for d in _dias_de_salario(hoje, ate)
        if salario and not vida_repo.tem_folha_do_mes(conn, carreira_id, d.isoformat())
    ]
    # carregar as ligas custa: só quando algo muda no atleta
    atleta = None
    if pendentes or segundas:
        campeonato = campeonato or carregar_mundo(sim)
        _, atleta = regras.achar_atleta(campeonato, carreira_id)
        if atleta is None:
            raise CarreiraJogadorInvalida("O atleta não está integrado a um elenco")
        plano.update(campeonato=campeonato, atleta=atleta)

    carteira = vida_repo.carteira(conn, carreira_id)
    saldo = carteira["saldo"] if carteira else 0
    perfil = carreira_repo.buscar(conn, carreira_id)
    ultimo_treino = perfil["ultimo_treino"]
    dia_do_jogo = _dia_do_jogo(sim)

    # a chegada do dia (minuto -1) vem antes das atividades dele
    eventos = [(d.isoformat(), -1, 0, "salario", None) for d in entradas]
    eventos += [(d.isoformat(), -1, 1, "segunda", None) for d in segundas]
    eventos += [(a["data"], a["inicio_minuto"], 2, "atividade", a) for a in pendentes]
    for data, _, _, tipo, a in sorted(eventos, key=lambda e: e[:3]):
        if tipo == "salario":
            saldo += salario
            plano["lancamentos"].append(
                (data, "entrada", "salario", "Salário do mês", salario))
            continue
        if tipo == "segunda":
            atleta.bem_estar = regras.bem_estar_na_segunda(atleta.bem_estar)
            continue

        regra = regras.ATIVIDADES[a["atividade"]]
        dia = date.fromisoformat(data)
        try:
            if regra["custo"] > saldo:
                raise ValueError("Saldo insuficiente no dia")
            if (a["atividade"] == "treino_individual" and ultimo_treino
                    and (dia - date.fromisoformat(ultimo_treino)).days
                    < regras.INTERVALO_TREINO_DIAS):
                raise ValueError("Já houve um treino individual nos últimos sete dias")
            resultado = regras.aplicar_atividade(
                atleta, a["atividade"], a["foco"],
                vespera=dia == dia_do_jogo - timedelta(days=1),
            )
        except ValueError as exc:
            plano["encerradas"].append((a["id"], "cancelada", {"motivo": str(exc)}))
            continue
        if a["atividade"] == "treino_individual":
            ultimo_treino = data
            plano["treinos"].append((data, resultado))
        if regra["custo"]:
            saldo -= regra["custo"]
            resultado["custo"] = regra["custo"]
            plano["lancamentos"].append(
                (data, "despesa", a["atividade"], regra["nome"], regra["custo"]))
        plano["encerradas"].append((a["id"], "concluida", resultado))
    return plano


def gravar(conn, sim, plano, salvar_estado=True):
    """Grava o plano na transação de quem anda com o calendário. Na rodada,
    `salvar_estado=False`: ela mesma grava o elenco e o estado."""
    travar(conn, sim)
    carreira_id, momento = sim["carreira_jogador_id"], agora()
    for atividade_id, estado, resultado in plano["encerradas"]:
        if not vida_repo.encerrar_atividade(conn, atividade_id, estado, resultado, momento):
            raise CarreiraJogadorInvalida("A agenda mudou em outra aba: atualize e tente de novo")
    for data, tipo, categoria, descricao, valor in plano["lancamentos"]:
        vida_repo.lancar(
            conn, carreira_id=carreira_id, simulacao_id=sim["id"], data=data,
            tipo=tipo, categoria=categoria, descricao=descricao, valor=valor,
            agora=momento,
        )
    if plano["treinos"]:
        jogador = jogador_repo.buscar_da_carreira(conn, sim["id"], carreira_id)
        for data, treino in plano["treinos"]:
            registrar_treino(conn, sim, jogador["id"], data, treino)
    atleta = plano["atleta"]
    if atleta is None:
        return
    if salvar_estado:
        salvar_mundo(conn, sim, plano["campeonato"], atleta)
    else:
        carreira_repo.definir_bem_estar(conn, carreira_id, atleta.bem_estar)


def registrar_treino(conn, sim, jogador_id, dia, treino):
    carreira_repo.definir_ultimo_treino(conn, sim["carreira_jogador_id"], dia)
    carreira_repo.registrar_treino(
        conn, carreira_id=sim["carreira_jogador_id"], simulacao_id=sim["id"],
        jogador_id=jogador_id, dia=dia, foco=treino["foco"],
        antes=treino["antes"], depois=treino["depois"], energia=treino["energia"],
        ganho=treino["ganho"],
    )


def abrir_carteira(conn, carreira_id, simulacao_id, data, salario):
    """As luvas do primeiro contrato: um mês de salário para começar."""
    vida_repo.lancar(
        conn, carreira_id=carreira_id, simulacao_id=simulacao_id, data=data,
        tipo="entrada", categoria="luvas", descricao="Luvas do primeiro contrato",
        valor=regras.salario_mensal(salario), agora=agora(),
    )


def virar_temporada(conn, sim, nova_id, inicio, salario):
    """As férias: os salários dos meses sem jogo, pelo contrato que valia, e
    a agenda antiga limpa. `sim` é a temporada que terminou."""
    carreira_id = sim["carreira_jogador_id"]
    fim = calendario.data_da_rodada(sim["temporada"], sim["rodadas"])
    valor = regras.salario_mensal(salario)
    for dia in _dias_de_salario(fim, inicio):
        if valor and not vida_repo.tem_folha_do_mes(conn, carreira_id, dia.isoformat()):
            vida_repo.lancar(
                conn, carreira_id=carreira_id, simulacao_id=nova_id,
                data=dia.isoformat(), tipo="entrada", categoria="salario",
                descricao="Salário do mês", valor=valor, agora=agora(),
            )


def encerrar_temporada(conn, sim):
    vida_repo.cancelar_pendentes(
        conn, sim["carreira_jogador_id"], "A temporada terminou", agora()
    )


# ---------------------------------------------------------------------------
# a agenda da semana
# ---------------------------------------------------------------------------

def _evento(tipo, nome, horario, **extra):
    return {"tipo": tipo, "nome": nome, "inicio_minuto": horario[0],
            "duracao_minutos": horario[1], "hora": regras.hora_formatada(horario[0]),
            "ate": regras.hora_formatada(sum(horario)), **extra}


def compromissos(sim, campeonato, dias):
    """{dia: [eventos]} do clube: as partidas do calendário do save e os
    treinos do elenco. `disputada` diz se o jogo já aconteceu. Sem clube,
    a agenda é toda do atleta."""
    dono, _ = regras.achar_atleta(campeonato, sim["carreira_jogador_id"])
    agenda = {dia: [] for dia in dias}
    if dono is None:
        return agenda
    clube, temporada, rodada = dono.nome, sim["temporada"], sim["rodada_atual"]

    def jogo(dia, horario, competicao, mandante, visitante, disputada):
        if dia in agenda and clube in (mandante, visitante):
            em_casa = mandante == clube
            adversario = visitante if em_casa else mandante
            agenda[dia].append(_evento(
                "partida", f"{competicao}: {'x' if em_casa else '@'} {adversario}", horario,
                adversario=adversario, mando="casa" if em_casa else "fora",
                competicao=competicao, disputada=disputada,
            ))

    for r in range(max(1, rodada - 1), min(rodada + 1, len(campeonato.calendario)) + 1):
        for mandante, visitante in campeonato.calendario[r - 1]:
            jogo(calendario.data_da_rodada(temporada, r), regras.JOGO_LIGA, "Liga",
                 mandante.nome, visitante.nome, r < rodada)
        for chave in (campeonato.copa.chaves_da_rodada(r) if campeonato.copa else []):
            nome = campeonato.copa.copa(chave.split(":")[0]).nome
            for j in campeonato.copa.fases.get(chave) or []:
                jogo(calendario.data_da_copa(temporada, r), regras.JOGO_COPA, nome,
                     j["mandante"], j["visitante"], bool(j["vencedor"]))
    for dia, eventos in agenda.items():
        if dia.weekday() in regras.DIAS_TREINO_CLUBE and not eventos:
            eventos.append(_evento("treino_clube", "Treino do clube", regras.TREINO_CLUBE))
    return agenda


def _minuto_atual(eventos_de_hoje):
    """Depois de uma partida, o dia continua a partir do apito final."""
    return max((e["inicio_minuto"] + e["duracao_minutos"]
                for e in eventos_de_hoje if e.get("disputada")), default=0)


def _semana(sim):
    """Os sete dias a partir de hoje, até o último jogo da temporada."""
    fim = calendario.data_da_rodada(sim["temporada"], sim["rodadas"])
    return [d for d in regras.semana_de(data_de(sim)) if d <= fim]


def _marcada(a):
    regra = regras.ATIVIDADES[a["atividade"]]
    return {
        **_evento(a["atividade"], regra["nome"],
                  (a["inicio_minuto"], a["duracao_minutos"])),
        "id": a["id"], "data": a["data"], "foco": a["foco"], "estado": a["estado"],
        "custo": regra["custo"],
        "resultado": json.loads(a["resultado"]) if a["resultado"] else None,
    }


def visao(conn, sim, campeonato):
    """O bloco `rotina` da tela do atleta. `campeonato` None: temporada
    encerrada, sem semana para planejar."""
    carreira_id = sim["carreira_jogador_id"]
    carteira = vida_repo.carteira(conn, carreira_id)
    semana = []
    if campeonato is not None:
        dias = _semana(sim)
        clube = compromissos(sim, campeonato, dias)
        marcadas = [_marcada(a) for a in vida_repo.atividades(
            conn, carreira_id, dias[0].isoformat(), dias[-1].isoformat())]
        semana = [{
            "data": dia.isoformat(), "data_fmt": calendario.formatar(dia),
            "compromissos": clube[dia],
            "atividades": [m for m in marcadas if m["data"] == dia.isoformat()],
        } for dia in dias]
    return {
        "semana": semana,
        "catalogo": [{"id": k, **v} for k, v in regras.ATIVIDADES.items()],
        "recentes": [_marcada(a) for a in vida_repo.encerradas_recentes(conn, carreira_id)],
        "saldo": carteira["saldo"] if carteira else 0,
        "movimentos": [dict(m) for m in vida_repo.movimentos(conn, carreira_id, 8)],
    }


def sim_aberta(conn, simulacao_id):
    sim = simulacao_repo.buscar(conn, simulacao_id)
    if sim is None:
        return None
    if sim["modo_jogo"] != "jogador":
        raise CarreiraJogadorInvalida("Este save não é uma carreira de jogador")
    if sim["estado"] != "em_andamento":
        raise CarreiraJogadorInvalida("A temporada já terminou")
    return sim


def agendar(simulacao_id, data, hora, atividade, foco=None):
    """Marca uma atividade nos próximos sete dias. None se o save não existe."""
    conn = conectar()
    try:
        sim = sim_aberta(conn, simulacao_id)
        if sim is None:
            return None
        if atividade not in regras.ATIVIDADES:
            raise CarreiraJogadorInvalida("Atividade desconhecida")
        try:
            inicio, dia = regras.hora_em_minutos(hora), date.fromisoformat(data)
        except ValueError as exc:
            raise CarreiraJogadorInvalida(str(exc)) from exc
        dias = _semana(sim)
        if dia not in dias:
            raise CarreiraJogadorInvalida("Escolha um dos próximos sete dias da temporada")

        campeonato = carregar_mundo(sim)
        carreira_id = sim["carreira_jogador_id"]
        _, atleta = regras.achar_atleta(campeonato, carreira_id)
        if atleta is None:
            raise CarreiraJogadorInvalida("O atleta não está integrado a um elenco")
        if atividade != "treino_individual":
            foco = None
        elif foco not in atleta.atributos:
            raise CarreiraJogadorInvalida("Foco de treino incompatível com a posição")
        do_clube = compromissos(sim, campeonato, dias)[dia]
        if dia == dias[0] and inicio < _minuto_atual(do_clube):
            raise CarreiraJogadorInvalida("Esse horário já passou")

        with conn:
            travar(conn, sim)   # as checagens abaixo valem até o INSERT
            _conferir_agenda(conn, carreira_id, dia, inicio, atividade, do_clube)
            vida_repo.criar_atividade(
                conn, carreira_id=carreira_id, simulacao_id=simulacao_id,
                data=dia.isoformat(), inicio_minuto=inicio,
                duracao_minutos=regras.ATIVIDADES[atividade]["duracao"],
                atividade=atividade, foco=foco, criada_em=agora(),
            )
        return True
    finally:
        conn.close()


def _conferir_agenda(conn, carreira_id, dia, inicio, atividade, do_clube):
    regra = regras.ATIVIDADES[atividade]
    segunda = dia - timedelta(days=dia.weekday())
    # uma semana para cada lado: o teto semanal e o intervalo do treino
    vizinhas = [
        _marcada(a) for a in vida_repo.atividades(
            conn, carreira_id, (dia - timedelta(days=6)).isoformat(),
            (dia + timedelta(days=6)).isoformat(),
        )
    ]
    # a cancelada não ocupa horário de ninguém
    no_dia = [a for a in vizinhas if a["data"] == dia.isoformat() and a["estado"] != "cancelada"]
    motivo = regras.motivo_incompativel(atividade, inicio, [*do_clube, *no_dia])
    if motivo:
        raise CarreiraJogadorInvalida(motivo)
    iguais = [date.fromisoformat(a["data"]) for a in vizinhas
              if a["tipo"] == atividade and a["estado"] != "cancelada"]
    if dia in iguais:
        raise CarreiraJogadorInvalida("Essa atividade já está marcada neste dia")
    na_semana = [d for d in iguais if segunda <= d < segunda + timedelta(days=7)]
    if len(na_semana) >= regra["por_semana"]:
        raise CarreiraJogadorInvalida(
            f"{regra['nome']}: o limite é de {regra['por_semana']} por semana")
    if atividade == "treino_individual":
        ultimo = carreira_repo.buscar(conn, carreira_id)["ultimo_treino"]
        if ultimo:
            iguais.append(date.fromisoformat(ultimo))
        if any(abs((dia - d).days) < regras.INTERVALO_TREINO_DIAS for d in iguais):
            raise CarreiraJogadorInvalida("O treino individual pede sete dias de intervalo")


def desmarcar(simulacao_id, atividade_id):
    """Tira da agenda algo que ainda não aconteceu."""
    conn = conectar()
    try:
        sim = sim_aberta(conn, simulacao_id)
        if sim is None:
            return None
        with conn:
            if not vida_repo.remover_atividade(conn, sim["carreira_jogador_id"], atividade_id):
                raise CarreiraJogadorInvalida("Essa atividade não está mais na agenda")
        return True
    finally:
        conn.close()
