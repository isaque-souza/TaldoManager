"""Como o atleta da carreira cresce, se mantém e declina.

Só os atributos evoluem; o nível (overall) é a média deles, com o peso que a
posição dá a cada um. As frações ficam guardadas em `atributos_bonus`: um
atributo mostra o ponto inteiro já completo.

- Toda rodada o atleta cresce um pouco com o clube: mais se joga, se entra
  descansado e se treina entre jogadores melhores que ele.
- Treino individual e academia somam em cima, no atributo trabalhado.
- O ganho é uma fração do que falta: some ao chegar perto do potencial, que é
  uma referência e nunca puxa um atributo para baixo.
- A partir dos 30 o corpo cai antes da técnica, em ritmo próprio de cada um;
  treinar e jogar seguram parte da queda.

Nada aqui sorteia. Os outros jogadores do mundo seguem `domain/evolucao.py`.
"""

import hashlib
import math

from app.domain import atributos

# quanto cada atributo pesa no nível, na ordem de atributos.LINHA
# (VEL, FIN, PAS, DRI, MAR, FIS)
_PESOS = {
    "Zagueiro":         (0.15, 0.05, 0.12, 0.08, 0.35, 0.25),
    "Lateral":          (0.25, 0.05, 0.18, 0.12, 0.25, 0.15),
    "Volante":          (0.10, 0.05, 0.24, 0.09, 0.30, 0.22),
    "Meia central":     (0.12, 0.10, 0.30, 0.20, 0.13, 0.15),
    "Meia-atacante":    (0.14, 0.18, 0.27, 0.27, 0.06, 0.08),
    "Ponta":            (0.28, 0.16, 0.16, 0.28, 0.04, 0.08),
    "Segundo atacante": (0.18, 0.28, 0.16, 0.24, 0.04, 0.10),
    "Centroavante":     (0.18, 0.36, 0.08, 0.14, 0.04, 0.20),
}
PESOS = {f: dict(zip(atributos.LINHA, p)) for f, p in _PESOS.items()}
PESOS["Goleiro"] = {"reflexos": 0.55, "posicionamento": 0.45}

RODADAS_POR_ANO = 38
GANHO_NO_CLUBE = 0.22        # do que falta, num ano jogando sempre
PARTE_SEM_JOGAR = 0.45       # só o treino do clube
PARTE_LESIONADO = 0.2
PARTE_SEM_CLUBE = 0.25
MINUTOS_CHEIOS = 70          # a partir daqui a partida vale inteira
GANHO_TREINO = 0.0084        # do que falta ao atributo, por sessão
GANHO_ACADEMIA = 0.002
PESO_DE_REFERENCIA = 0.3     # quem tem poucos atributos (goleiro) treina cada um mais devagar
FOLGA_DO_ATRIBUTO = 6        # um atributo pode passar o potencial do nível
RETA_FINAL = 8               # a menos disto do potencial, o ganho encolhe
GANHO_MINIMO = 0.1           # nunca é uma parede

IDADE_DECLINIO = 30
CARREIRA_LONGA_GOLEIRO = 3   # anos a mais antes de cair
# do treino de quem já declina: pontos por sessão, para segurar a queda
MANUTENCAO_TREINO = 0.035
MANUTENCAO_ACADEMIA = 0.012
# o quanto cada atributo sente a idade
_IDADE_PESA = {
    "velocidade": 2.0, "fisico": 1.6, "drible": 1.0, "marcacao": 0.7,
    "finalizacao": 0.5, "passe": 0.3, "reflexos": 1.4, "posicionamento": 0.5,
}


def pesos(funcao):
    return PESOS.get(funcao) or PESOS["Meia central"]


def nivel(valores, funcao):
    """O nível com decimais que estes atributos dão na posição."""
    return sum(valores[a] * p for a, p in pesos(funcao).items())


def nivel_inteiro(valores, funcao):
    return math.floor(nivel(valores, funcao) + 0.5 + 1e-9)


def _aplicar(atleta, ganhos):
    """Soma `ganhos` ({atributo: pontos}) e leva o nível junto."""
    antes = atributos.exatos(atleta)
    depois = {
        a: max(atributos.MINIMO, min(atributos.MAXIMO, v + ganhos.get(a, 0)))
        for a, v in antes.items()
    }
    variacao = nivel_inteiro(depois, atleta.funcao) - nivel_inteiro(antes, atleta.funcao)
    atleta.overall = max(atributos.MINIMO, min(atributos.MAXIMO, atleta.overall + variacao))
    # o que se guarda é a diferença para a base do nível: refeita quando ele
    # muda, senão cada ponto de nível subiria todos os atributos de novo
    base = atributos.base(atleta)
    atleta.atributos_bonus = {a: round(depois[a] - base[a], 4) for a in depois}


def _ritmo(idade):
    if idade <= 20:
        return 1.0
    if idade <= 23:
        return 0.85
    if idade <= 26:
        return 0.65
    if idade < IDADE_DECLINIO:
        return 0.35
    return 0.0


def _condicao(energia):
    """Cansado, o corpo aproveita menos o trabalho."""
    if energia >= 70:
        return 1.0
    if energia >= 50:
        return 0.85
    return 0.6 if energia >= 30 else 0.35


def _idade_do_corpo(atleta):
    return atleta.idade - (CARREIRA_LONGA_GOLEIRO if atleta.posicao == "Goleiro" else 0)


def em_declinio(atleta):
    return _idade_do_corpo(atleta) >= IDADE_DECLINIO


def _longevidade(nome):
    """De 0,75 (envelhece bem) a 1,25, fixo de cada atleta."""
    return 0.75 + hashlib.sha256(f"longevidade:{nome}".encode()).digest()[0] / 510


def _queda_por_ano(idade):
    if idade < IDADE_DECLINIO:
        return 0.0
    if idade <= 31:
        return 0.6
    if idade <= 33:
        return 1.3
    return 2.2 if idade <= 35 else 3.0


def teto_do_atributo(atleta):
    return min(atributos.MAXIMO, atleta.potencial + FOLGA_DO_ATRIBUTO)


def treinar(atleta, atributo, por_sessao=GANHO_TREINO, manutencao=MANUTENCAO_TREINO):
    """Uma sessão no `atributo`. Devolve os pontos ganhos (com decimais)."""
    valor = atributos.exatos(atleta)[atributo]
    falta = teto_do_atributo(atleta) - valor
    if falta <= 0:
        return 0.0
    atual = nivel(atributos.exatos(atleta), atleta.funcao)
    if em_declinio(atleta):
        ganho = manutencao if atual < atleta.potencial + 0.4 else 0.0
    else:
        perto = max(GANHO_MINIMO, min(1.0, (atleta.potencial - atual) / RETA_FINAL))
        if atual >= atleta.potencial + 1:
            perto = 0.0
        ganho = (por_sessao * _ritmo(_idade_do_corpo(atleta)) * falta * perto
                 * min(1.0, PESO_DE_REFERENCIA / pesos(atleta.funcao)[atributo]))
    ganho = min(falta, ganho * _condicao(atleta.energia))
    _aplicar(atleta, {atributo: ganho})
    return round(ganho, 3)


def minutos(partidas, nome):
    """Quanto o atleta jogou nas `partidas` de uma rodada."""
    return sum(
        (90 if a["saiu_min"] is None else a["saiu_min"]) - (a["entrou_min"] or 0)
        for p in partidas for a in p["atuacoes"] if a["jogador"] == nome
    )


def fator_do_elenco(atleta, clube):
    """Treinar com jogadores melhores puxa para cima (0,9 a 1,1)."""
    media = sum(j.overall for j in clube.jogadores) / len(clube.jogadores)
    return max(0.9, min(1.1, 1 + (media - atleta.overall) * 0.01))


def passar_rodada(atleta, clube, minutos, energia):
    """Uma rodada de vida profissional: o crescimento com o clube e, depois
    dos 30, a idade. `clube` None = livre; `energia`: a de antes do jogo."""
    if clube is None:
        parte = PARTE_SEM_CLUBE
    elif minutos:
        parte = PARTE_SEM_JOGAR + (1 - PARTE_SEM_JOGAR) * min(1.0, minutos / MINUTOS_CHEIOS)
    else:
        parte = PARTE_LESIONADO if atleta.lesionado else PARTE_SEM_JOGAR
    idade = _idade_do_corpo(atleta)
    valores = atributos.exatos(atleta)
    peso = pesos(atleta.funcao)

    if idade >= IDADE_DECLINIO:
        queda = (_queda_por_ano(idade) * _longevidade(atleta.nome)
                 * (1.15 - 0.3 * parte) / RODADAS_POR_ANO)
        sente = sum(_IDADE_PESA[a] * p for a, p in peso.items())
        _aplicar(atleta, {a: -queda * _IDADE_PESA[a] / sente for a in peso})
        return

    falta = atleta.potencial - nivel(valores, atleta.funcao)
    if falta <= 0:
        return
    ganho = (GANHO_NO_CLUBE * _ritmo(idade) * falta * parte * _condicao(energia)
             * (fator_do_elenco(atleta, clube) if clube else 1.0) / RODADAS_POR_ANO)
    # cresce mais no que a posição pede e onde ainda há espaço
    teto = teto_do_atributo(atleta)
    direcao = {a: p * max(0.0, teto - valores[a]) for a, p in peso.items()}
    soma = sum(direcao[a] * peso[a] for a in peso)
    if soma:
        _aplicar(atleta, {a: ganho * d / soma for a, d in direcao.items()})


def virar_ano(atleta, idade, overall, potencial):
    """A virada só faz aniversário: o nível e o potencial de antes ficam. Em
    declínio, a referência passa a ser o que ele ainda é."""
    atleta.idade, atleta.overall, atleta.potencial = idade + 1, overall, potencial
    if em_declinio(atleta):
        atleta.potencial = overall


def progresso(linha, bonus):
    """{atributo: % do caminho até o próximo ponto}, da linha do banco."""
    inteiros = atributos.calcular(
        linha["nome"], linha["posicao"], linha["funcao"], linha["overall"])
    return {a: int((v + bonus.get(a, 0) + 1e-6) % 1 * 100) for a, v in inteiros.items()}
