"""Propostas de contrato para o atleta da carreira.

O mercado é o mesmo do Manager: preço, vaga no elenco, papel e salário saem
de `mercado`, `ofertas`, `contrato` e `vontade`. Aqui só se decide quem
procura o atleta e como o clube reage quando ele pede mais.

A procura é um peso por clube (`procura`): sobe com o encaixe no nível dos
titulares, a carência na posição, a fase e a promessa; cai com a idade, com o
preço e com a distância de prestígio. Quanto mais em evidência o atleta, mais
longe ele é visto. O total decide se alguém aparece; cada peso, quem.

O sorteio usa um gerador próprio (`semente`), como as ofertas da CPU: não
mexe na corrente de RNG das partidas.
"""

import math
import random
from dataclasses import dataclass

from app.domain import (
    carreira, contrato, divisoes, emprestimo, mercado,
    mercado_cpu, ofertas, papeis, vontade,
)

TRANSFERENCIA, RENOVACAO = "transferencia", "renovacao"
EMPRESTIMO, LIVRE = "emprestimo", "livre"
MULTA = "3x"
MAX_INTERESSADOS = 3
PROCURA_CHEIA = 60.0             # com esta soma de pesos, ~63% de aparecer alguém
PROCURA_QUER_SAIR = 4            # quem quer sair é oferecido: a procura multiplica
CHANCE_OUTRO = 0.4               # de um segundo (e terceiro) clube entrar na disputa
FOLGA_DE_NIVEL = 4.0             # pontos de distância do titular que ainda encaixam
JOGOS_PARA_AVALIAR = 10
ALCANCE_BASE = 0.08              # salto de prestígio sem nenhuma evidência
QUEDA_ALEM_DO_ALCANCE = 0.10
PARTE_DO_MERITO = 0.6            # ver `_prestigio_de_referencia`
GASTO_CONFORTAVEL = 0.4          # do caixa do comprador
# renovação automática: o salário anda parte do caminho até o de mercado
PARTE_DO_REAJUSTE, CORTE_MAXIMO = 0.6, 0.2
DEFASAGEM_PARA_RENOVAR = 1.5     # o clube antecipa a conversa
FAIXA_CHEGADA = (0.95, 1.10)     # sobre o que o atleta pediria
FAIXA_RENOVACAO = (0.92, 1.02)
FAIXA_TETO = (1.05, 1.20)        # até onde o clube vai, sem dizer
CHANCE_LIVRE = 0.4               # sem clube, por rodada fora da janela
MARGEM_APOSTA = 8                # quanto a promessa pode estar abaixo do titular
MARGEM_DESISTENCIA = 1.15        # acima do teto por mais que isto, desiste


@dataclass
class Proposta:
    tipo: str
    clube: str
    valor: int                   # o que o clube paga ao outro (0 na renovação)
    salario: int
    salario_teto: int
    anos: int
    papel: str
    interesse: str | None = None
    duracao: str | None = None   # só no empréstimo: turno | temporada
    parte: int | None = None     # % do salário que o clube de fora paga


@dataclass
class Momento:
    """O que o mercado vê do atleta na temporada."""
    partidas: int = 0
    nota: float = 0.0
    minutos: int = 0
    rodadas: int = 0             # já jogadas pelo campeonato

    @property
    def presenca(self):
        """De 0 a 1: quanto dos minutos possíveis ele jogou."""
        return min(1.0, self.minutos / (90 * self.rodadas)) if self.rodadas else 0.3

    @property
    def fase(self):
        """De -1 a 1, em volta da nota comum (6,5)."""
        if self.partidas < JOGOS_PARA_AVALIAR:
            return 0.0
        return max(-1.0, min(1.0, (self.nota - 6.5) / 1.0))


def semente(perfil, temporada, rodada):
    """`perfil`: a linha de `carreira_jogador`."""
    save = perfil["seed"] if perfil["seed"] is not None else perfil["criada_em"]
    return random.Random(f"propostas-atleta:{save}:{perfil['id']}:{temporada}:{rodada}")


def chance_de_interesse(total, quer_sair=False):
    """De aparecer ao menos um clube, pela soma da procura."""
    if quer_sair:
        total *= PROCURA_QUER_SAIR
    return 1 - math.exp(-total / PROCURA_CHEIA)


def _mil(valor):
    return max(1_000, round(valor / 1_000) * 1_000)


def _anos(atleta, rng):
    maximo = min(4, contrato.duracao_max(atleta))
    return rng.randint(min(2, maximo), maximo)


def quer(clube, atleta):
    """O clube precisa do atleta agora, ou aposta no que ele pode virar."""
    if ofertas._precisa(clube, atleta):
        return True
    if (atleta.idade > papeis.IDADE_PROMESSA
            or atleta.potencial - atleta.overall < papeis.MARGEM_PROMESSA):
        return False
    pior = mercado_cpu.pior_titular(clube, atleta.posicao)
    return (pior is not None and atleta.potencial > pior
            and atleta.overall >= pior - MARGEM_APOSTA)


def aceita_desconto(atleta, atual):
    """Com o pedido de saída, o clube facilita, menos se é o craque dele."""
    return not mercado.eh_craque(atual, atleta)


def _nivel_visto(atleta):
    """O nível pelo qual os clubes o medem: no jovem, conta parte do que ele
    ainda pode crescer."""
    aposta = 0.2 if atleta.idade <= 18 else 0.15 if atleta.idade <= 21 else 0.0
    return atleta.overall + aposta * max(0, atleta.potencial - atleta.overall)


def _encaixe(clube, atleta, nivel=None):
    """1 = o nível de quem joga lá; cai para quem sobra e para quem falta."""
    nivel = _nivel_visto(atleta) if nivel is None else nivel
    titular = mercado_cpu.pior_titular(clube, atleta.posicao)
    if not titular:              # não tem nem quem ponha em campo
        titular = min(j.overall for j in clube.jogadores)
    return math.exp(-(((nivel - titular - 1) / FOLGA_DE_NIVEL) ** 2) / 2)


def _alcance(atleta, atual, momento):
    """Quanto prestígio (0 a 1) acima do clube dele ainda o enxerga."""
    promessa = max(0, atleta.potencial - 80) / 100 if atleta.idade <= 21 else 0
    alcance = (ALCANCE_BASE + 0.12 * momento.presenca + 0.15 * max(0.0, momento.fase)
               + 0.25 * atleta.fama / 100 + promessa)
    # a segunda divisão aparece menos
    return alcance if divisoes.eh_primeira(atual.liga) else alcance * 0.7


def _prestigio_de_referencia(atleta, atual, clubes, prestigio):
    """De onde ele é olhado: o clube dele, puxado para o lugar que o futebol
    de hoje (não o potencial) merece, se for mais alto."""
    encaixes = [(_encaixe(c, atleta, atleta.overall), prestigio[c.nome]) for c in clubes]
    total = sum(e for e, _ in encaixes)
    meu = prestigio[atual.nome]
    if total < 0.01:             # fora da régua: bom demais ou fraco demais para todos
        melhor = max(j.overall for c in clubes for j in c.jogadores if j is not atleta)
        do_nivel = 100 if atleta.overall >= melhor - FOLGA_DE_NIVEL else 0
    else:
        do_nivel = sum(e * p for e, p in encaixes) / total
    return meu + PARTE_DO_MERITO * max(0, do_nivel - meu)


def _peso(clube, atleta, momento):
    """O interesse do clube, sem olhar o prestígio nem o preço."""
    peso = _encaixe(clube, atleta) * (1 + 0.6 * momento.fase)
    na_posicao = sum(1 for j in clube.jogadores if j.posicao == atleta.posicao)
    if na_posicao < 2 * mercado.vagas(clube, atleta.posicao):
        peso *= 1.4
    if atleta.idade >= 33:
        return peso * 0.35
    return peso * (0.7 if atleta.idade >= 30 else 1.0)


def _distancia(diferenca, alcance):
    """`diferenca`: prestígio do interessado menos o de referência (0 a 1)."""
    if diferenca >= 0:
        return math.exp(-max(0.0, diferenca - alcance) / QUEDA_ALEM_DO_ALCANCE)
    return math.exp(-max(0.0, -diferenca - 0.15) / 0.3)


def _cabe_no_caixa(clube, preco):
    if preco <= 0:
        return 1.0
    return min(1.0, GASTO_CONFORTAVEL * max(0, clube.dinheiro) / preco) ** 2


def _sortear(interessados, rng):
    """De 1 a `MAX_INTERESSADOS` dos `(peso, ...)`, os mais interessados com
    mais chance."""
    restam, escolhidos = list(interessados), []
    while restam and len(escolhidos) < MAX_INTERESSADOS:
        if escolhidos and rng.random() >= CHANCE_OUTRO:
            break
        i = rng.choices(range(len(restam)), [c[0] for c in restam])[0]
        escolhidos.append(restam.pop(i))
    return escolhidos


def _oferta(tipo, atleta, clube, atual, clubes, prestigio, valor, rng):
    """Uma proposta com contrato novo; `atual` None = ele está livre."""
    papel = contrato.papel_esperado(clube, atleta)
    interesse = vontade.interesse(atleta, clube, atual, clubes, prestigio)
    pedido = contrato.salario_pedido_chegada(atleta, clube, atual, MULTA, papel, interesse)
    salario = _mil(pedido * rng.uniform(*FAIXA_CHEGADA))
    return Proposta(
        tipo, clube.nome, valor, salario, _mil(salario * rng.uniform(*FAIXA_TETO)),
        _anos(atleta, rng), papel, ", ".join(interesse.motivos[:2]) or None,
    )


def motivo_impossivel(atleta, atual, comprador, preco):
    """Por que o negócio não pode sair agora (None = pode)."""
    if mercado.sao_rivais(atual, comprador):
        return f"{atual.nome} não negocia com o rival"
    return (mercado.motivo_saida_bloqueada(atual, atleta)
            or mercado.motivo_entrada_bloqueada(comprador, preco))


def procura(atleta, atual, clubes, momento):
    """[(peso, clube, preço)] de quem compraria o atleta agora."""
    prestigio = vontade.prestigio(clubes)
    alcance = _alcance(atleta, atual, momento)
    referencia = _prestigio_de_referencia(atleta, atual, clubes, prestigio)
    lista = []
    for clube in clubes:
        if clube is atual or not quer(clube, atleta):
            continue
        preco = mercado.preco_pedido(atleta, atual, clube)
        if atleta.a_venda and aceita_desconto(atleta, atual):
            preco = mercado._arredondar(preco * ofertas.DESCONTO_A_VENDA)
        if motivo_impossivel(atleta, atual, clube, preco) is not None:
            continue
        distancia = (prestigio[clube.nome] - referencia) / 100
        peso = (_peso(clube, atleta, momento) * _distancia(distancia, alcance)
                * _cabe_no_caixa(clube, preco))
        if peso > 0.001:
            lista.append((peso, clube, preco))
    return lista


def de_transferencia(atleta, atual, clubes, rng, momento, quer_sair=False):
    """As propostas de uma janela: de 0 a `MAX_INTERESSADOS`. Se ele pediu
    para sair (`a_venda`), o clube costuma pedir menos."""
    interessados = procura(atleta, atual, clubes, momento)
    if rng.random() >= chance_de_interesse(sum(c[0] for c in interessados), quer_sair):
        return []
    prestigio = vontade.prestigio(clubes)
    propostas = [
        _oferta(TRANSFERENCIA, atleta, clube, atual, clubes, prestigio, preco, rng)
        for _, clube, preco in _sortear(interessados, rng)
    ]
    return sorted(propostas, key=lambda p: (-p.salario, p.clube))


def de_emprestimo(atleta, atual, clubes, rodada, total_rodadas, duracao, rng):
    """Clubes que querem o atleta emprestado, com as regras do Manager para
    taxa e salário. Onde ele seria titular pesa mais."""
    possiveis = emprestimo.duracoes(rodada)
    if not possiveis:
        return []
    if duracao not in possiveis:
        duracao = emprestimo.TEMPORADA
    prestigio = vontade.prestigio(clubes)
    interessados = []
    for clube in clubes:
        if (clube is atual or not quer(clube, atleta)
                or emprestimo.motivo_nao_empresta(atleta, atual, clube)):
            continue
        parte = emprestimo.parte_que_banca(clube, atleta)
        taxa = emprestimo.taxa_base(atleta, rodada, duracao, total_rodadas, parte)
        if mercado.motivo_entrada_bloqueada(clube, taxa) is None:
            peso = _peso(clube, atleta, Momento())
            if mercado.seria_titular(clube, atleta):
                peso *= 4        # sai para jogar
            interessados.append((max(peso, 1e-6), clube, parte, taxa))
    return [
        Proposta(
            EMPRESTIMO, clube.nome, taxa, atleta.salario, atleta.salario,
            atleta.contrato_anos, contrato.papel_esperado(clube, atleta),
            ", ".join(vontade.interesse(
                atleta, clube, atual, clubes, prestigio).motivos[:2]) or None,
            duracao, parte,
        )
        for _, clube, parte, taxa in _sortear(interessados, rng)
    ]


def de_livre(atleta, clubes, rng, chance):
    """Sem clube, ele assina em qualquer época. Se ninguém precisa dele, os
    clubes de menos prestígio com vaga ainda oferecem um contrato."""
    if rng.random() >= chance:
        return []
    luvas = mercado.luvas(atleta)
    prestigio = vontade.prestigio(clubes)
    com_vaga = sorted(
        (c for c in clubes if mercado.motivo_entrada_bloqueada(c, luvas) is None),
        key=lambda c: (-prestigio[c.nome], c.nome),
    )
    interessados = [
        (max(_peso(c, atleta, Momento()), 1e-6), c) for c in com_vaga if quer(c, atleta)
    ] or [(1.0, c) for c in com_vaga[-MAX_INTERESSADOS:]]
    propostas = [
        _oferta(LIVRE, atleta, clube, None, clubes, prestigio, luvas, rng)
        for _, clube in _sortear(interessados, rng)
    ]
    return sorted(propostas, key=lambda p: (-p.salario, p.clube))


def de_renovacao(atleta, clube, rng):
    """No último ano de contrato, o clube procura o atleta; antes disso, só
    se ele já vale bem mais do que ganha e está jogando."""
    defasado = (atleta.partidas >= JOGOS_PARA_AVALIAR
                and atleta.salario_referencia() >= atleta.salario * DEFASAGEM_PARA_RENOVAR)
    if atleta.emprestimo or (atleta.contrato_anos > 1 and not defasado):
        return None
    salario = _mil(contrato.salario_pedido(atleta, clube, MULTA) * rng.uniform(*FAIXA_RENOVACAO))
    return Proposta(
        RENOVACAO, clube.nome, 0, salario, _mil(salario * rng.uniform(*FAIXA_TETO)),
        _anos(atleta, rng), contrato.papel_esperado(clube, atleta),
    )


def multa_do_contrato(atleta):
    return contrato.valor_multa(atleta, MULTA)


def renovar_sozinho(atleta):
    """O contrato que vence sem conversa: mesmo clube, salário a caminho do de
    mercado e multa pelo valor de hoje. Negociar costuma render mais. Conta a
    temporada que a virada ainda vai descontar."""
    veterano = atleta.idade >= contrato.IDADE_VETERANO
    anos = (carreira.ANOS_RENOVACAO_CPU_VETERANO if veterano
            else carreira.ANOS_RENOVACAO_CPU)
    salario = atleta.salario + PARTE_DO_REAJUSTE * (atleta.salario_referencia() - atleta.salario)
    salario = max(salario, atleta.salario * (1 - CORTE_MAXIMO))
    atleta.assinar_contrato(anos + 1, _mil(salario), multa_do_contrato(atleta))


def reagir_ao_pedido(salario, teto, pedido):
    """(resultado, salário) quando o atleta pede mais, uma vez só: "melhorou",
    "manteve" (a oferta de antes é a final) ou "retirou"."""
    if pedido <= salario:
        raise ValueError("Peça um salário maior que o da proposta")
    if pedido <= teto:
        return "melhorou", pedido
    if pedido <= teto * MARGEM_DESISTENCIA:
        return "manteve", salario
    return "retirou", salario
