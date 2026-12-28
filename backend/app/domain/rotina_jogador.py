"""Regras puras de agenda e atividades pessoais do atleta.

Nada aqui sorteia: a rotina não pode mexer na corrente de RNG do save. O
cansaço dos treinos do clube já está na recuperação que o motor faz entre as
partidas, então eles só ocupam horário na agenda.
"""

from datetime import timedelta


class CarreiraJogadorInvalida(ValueError):
    """Criação, treino, rotina ou leitura incompatível com o estado do save."""


# energia e bem_estar: o efeito ao concluir; por_semana: o teto de segunda a
# domingo. Cada atividade acontece no máximo uma vez por dia
ATIVIDADES = {
    "treino_individual": {"nome": "Treino individual", "duracao": 90, "custo": 0,
                          "energia": -12, "bem_estar": -2, "por_semana": 1},
    "academia": {"nome": "Academia", "duracao": 75, "custo": 40,
                 "energia": -8, "bem_estar": -1, "por_semana": 2},
    "fisioterapia": {"nome": "Fisioterapia", "duracao": 60, "custo": 90,
                     "energia": 5, "bem_estar": 0, "por_semana": 1},
    "recuperacao": {"nome": "Recuperação guiada", "duracao": 90, "custo": 70,
                    "energia": 12, "bem_estar": 0, "por_semana": 1},
    "alimentacao": {"nome": "Refeição planejada", "duracao": 60, "custo": 35,
                    "energia": 3, "bem_estar": 1, "por_semana": 3},
    "vida_social": {"nome": "Vida social", "duracao": 120, "custo": 120,
                    "energia": -4, "bem_estar": 3, "por_semana": 2},
    "descanso": {"nome": "Descanso", "duracao": 180, "custo": 0,
                 "energia": 8, "bem_estar": 1, "por_semana": 3},
}

ESFORCO_ALTO = {"treino_individual", "academia"}
DIAS_TREINO_CLUBE = {1, 3}  # terça e quinta
TREINO_CLUBE = (9 * 60 + 30, 120)      # (início, duração) em minutos
JOGO_LIGA = (16 * 60, 120)
JOGO_COPA = (21 * 60, 120)
INTERVALO_TREINO_DIAS = 7
ENERGIA_SEM_JOGO = 25     # o que quem está sem clube recupera por rodada
ENERGIA_MINIMA_ESFORCO = 25
SESSOES_POR_PONTO_FISICO = 4           # academias concluídas por +1
ENERGIA_SOCIAL_NA_VESPERA = -12        # sair na véspera do jogo cobra mais
ABERTURA, FECHAMENTO = 6 * 60, 24 * 60
SEGUNDA = 0
BEM_ESTAR_NEUTRO = 50


def semana_de(hoje):
    return [hoje + timedelta(days=i) for i in range(7)]


def hora_em_minutos(hora):
    try:
        h, m = (int(parte) for parte in hora.split(":"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("Informe o horário no formato HH:MM") from exc
    if not 0 <= h <= 23 or m not in (0, 15, 30, 45):
        raise ValueError("Use horas de 00:00 a 23:45 em intervalos de 15 minutos")
    return h * 60 + m


def hora_formatada(minuto):
    return f"{minuto // 60 % 24:02d}:{minuto % 60:02d}"


def conflita(inicio, duracao, evento):
    fim = inicio + duracao
    outro_inicio = evento["inicio_minuto"]
    outro_fim = outro_inicio + evento["duracao_minutos"]
    return inicio < outro_fim and outro_inicio < fim


def motivo_incompativel(atividade, inicio, eventos_do_dia):
    """Por que a atividade não cabe no dia (None se cabe). `eventos_do_dia`:
    compromissos do clube, partidas e o que o atleta já marcou."""
    duracao = ATIVIDADES[atividade]["duracao"]
    if inicio < ABERTURA or inicio + duracao > FECHAMENTO:
        return "A atividade precisa caber entre 06:00 e 24:00"
    for evento in eventos_do_dia:
        if conflita(inicio, duracao, evento):
            return f"Horário ocupado: {evento['nome']}"
    if atividade in ESFORCO_ALTO:
        tipos = {e["tipo"] for e in eventos_do_dia}
        if "partida" in tipos:
            return "Dia de jogo não combina com treino pesado"
        if "treino_clube" in tipos:
            return "O clube já treina neste dia: evite carga dupla"
    return None


def achar_atleta(campeonato, carreira_id):
    """(clube, jogador) do atleta da carreira; clube None se está livre."""
    for clube in campeonato.clubes:
        for jogador in clube.jogadores:
            if jogador.carreira_jogador_id == carreira_id:
                return clube, jogador
    for jogador in campeonato.livres:
        if jogador.carreira_jogador_id == carreira_id:
            return None, jogador
    return None, None


def rodada_sem_clube(atleta):
    """O que uma rodada faz por quem está livre: em campo, isso é da partida."""
    atleta.rodadas_lesao = max(0, atleta.rodadas_lesao - 1)
    atleta.jogos_suspensao = max(0, atleta.jogos_suspensao - 1)
    atleta.energia = min(100, atleta.energia + ENERGIA_SEM_JOGO)


def salario_mensal(salario):
    """O contrato é anual e cai na conta no dia 1º de cada mês."""
    return round((salario or 0) / 12)


def bem_estar_na_segunda(valor):
    """Sem cuidado, o bem-estar volta aos poucos para o neutro."""
    return valor - round((valor - BEM_ESTAR_NEUTRO) * 0.25)


def _somar(atleta, energia, bem_estar):
    atleta.energia = max(0, min(100, atleta.energia + energia))
    atleta.bem_estar = max(0, min(100, atleta.bem_estar + bem_estar))
    atleta.atualizar_condicao()


def aplicar_treino_individual(atleta, foco):
    """Aplica a mesma progressão semanal usada pela tela de carreira."""
    if foco not in atleta.atributos:
        raise ValueError("Foco de treino incompatível com a posição")
    if atleta.lesionado:
        raise ValueError("A fisioterapia precisa vir antes do treino")
    if atleta.energia < ENERGIA_MINIMA_ESFORCO:
        raise ValueError("O atleta precisa recuperar energia antes de treinar")
    antes = atleta.atributo(foco)
    if antes >= atleta.potencial:
        raise ValueError("Esse atributo já alcançou o potencial atual")
    atleta.atributos_bonus[foco] = atleta.atributos_bonus.get(foco, 0) + 1
    regra = ATIVIDADES["treino_individual"]
    _somar(atleta, regra["energia"], regra["bem_estar"])
    return {"foco": foco, "antes": antes, "depois": atleta.atributo(foco),
            "energia": round(atleta.energia), "bem_estar": atleta.bem_estar}


def aplicar_atividade(atleta, atividade, foco=None, academias=0, vespera=False):
    """Aplica os efeitos no atleta e devolve o resultado. ValueError quando
    ele não tem condição de fazer. `academias`: sessões concluídas antes
    desta; `vespera`: tem jogo no dia seguinte."""
    if atividade == "treino_individual":
        return aplicar_treino_individual(atleta, foco)
    regra = ATIVIDADES[atividade]
    if atividade in ESFORCO_ALTO:
        if atleta.lesionado:
            raise ValueError("Lesionado: a academia fica para depois")
        if atleta.energia < ENERGIA_MINIMA_ESFORCO:
            raise ValueError("Energia baixa demais para a academia")
    energia = regra["energia"]
    if atividade == "vida_social" and vespera:
        energia = ENERGIA_SOCIAL_NA_VESPERA
    _somar(atleta, energia, regra["bem_estar"])
    resultado = {"energia": round(atleta.energia), "bem_estar": atleta.bem_estar}

    if atividade == "fisioterapia" and atleta.rodadas_lesao > 1:
        # encurta a lesão, mas a última rodada fora é sempre cumprida
        atleta.rodadas_lesao -= 1
        resultado["rodadas_lesao"] = atleta.rodadas_lesao
    if atividade == "academia" and (academias + 1) % SESSOES_POR_PONTO_FISICO == 0:
        alvo = "reflexos" if atleta.posicao == "Goleiro" else "fisico"
        antes = atleta.atributo(alvo)
        if antes < atleta.potencial:
            atleta.atributos_bonus[alvo] = atleta.atributos_bonus.get(alvo, 0) + 1
            resultado["evolucao"] = {"atributo": alvo, "antes": antes,
                                     "depois": atleta.atributo(alvo)}
    return resultado
