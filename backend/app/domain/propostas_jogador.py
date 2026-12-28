"""Propostas de contrato para o atleta da carreira.

O mercado é o mesmo do Manager: preço, vaga no elenco, papel e salário saem
de `mercado`, `ofertas`, `contrato` e `vontade`. Aqui só se decide quem
procura o atleta e como o clube reage quando ele pede mais.

O sorteio usa um gerador próprio (`semente`), como as ofertas da CPU: não
mexe na corrente de RNG das partidas.
"""

import random
from dataclasses import dataclass

from app.domain import (
    contrato, emprestimo, mercado, mercado_cpu, ofertas, papeis, vontade,
)

TRANSFERENCIA, RENOVACAO = "transferencia", "renovacao"
EMPRESTIMO, LIVRE = "emprestimo", "livre"
MULTA = "3x"
MAX_INTERESSADOS = 3
CANDIDATOS = 8                   # sorteia entre os de mais prestígio
CHANCE_BASE = 0.55               # de aparecer alguém, por janela
CHANCE_BOA_FASE = 0.85           # 10 jogos ou mais com nota 7
JOGOS_BOA_FASE, NOTA_BOA_FASE = 10, 7.0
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


def semente(carreira_id, temporada, rodada):
    return random.Random(f"propostas-atleta:{carreira_id}:{temporada}:{rodada}")


def chance_de_interesse(partidas, nota, recusou_renovar=False):
    if recusou_renovar:
        return 1.0               # todos sabem que ele quer sair
    if partidas >= JOGOS_BOA_FASE and nota >= NOTA_BOA_FASE:
        return CHANCE_BOA_FASE
    return CHANCE_BASE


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


def _sortear(interessados, rng):
    interessados = interessados[:CANDIDATOS]
    if not interessados:
        return []
    return rng.sample(interessados, rng.randint(1, min(MAX_INTERESSADOS, len(interessados))))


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


def de_transferencia(atleta, atual, clubes, rng, chance):
    """As propostas de uma janela: de 0 a `MAX_INTERESSADOS`. Se ele pediu
    para sair (`a_venda`), o clube costuma pedir menos."""
    if rng.random() >= chance:
        return []
    prestigio = vontade.prestigio(clubes)
    interessados = []
    for clube in clubes:
        if clube is atual or not quer(clube, atleta):
            continue
        preco = mercado.preco_pedido(atleta, atual, clube)
        if atleta.a_venda and aceita_desconto(atleta, atual):
            preco = mercado._arredondar(preco * ofertas.DESCONTO_A_VENDA)
        if motivo_impossivel(atleta, atual, clube, preco) is None:
            interessados.append((clube, preco))
    interessados.sort(key=lambda c: (-prestigio[c[0].nome], c[0].nome))
    propostas = [
        _oferta(TRANSFERENCIA, atleta, clube, atual, clubes, prestigio, preco, rng)
        for clube, preco in _sortear(interessados, rng)
    ]
    return sorted(propostas, key=lambda p: (-p.salario, p.clube))


def de_emprestimo(atleta, atual, clubes, rodada, total_rodadas, duracao, rng):
    """Clubes que querem o atleta emprestado, com as regras do Manager para
    taxa e salário. Onde ele seria titular vem primeiro."""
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
            interessados.append((clube, parte, taxa))
    interessados.sort(key=lambda c: (
        not mercado.seria_titular(c[0], atleta), -prestigio[c[0].nome], c[0].nome))
    return [
        Proposta(
            EMPRESTIMO, clube.nome, taxa, atleta.salario, atleta.salario,
            atleta.contrato_anos, contrato.papel_esperado(clube, atleta),
            ", ".join(vontade.interesse(
                atleta, clube, atual, clubes, prestigio).motivos[:2]) or None,
            duracao, parte,
        )
        for clube, parte, taxa in _sortear(interessados, rng)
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
    interessados = [c for c in com_vaga if quer(c, atleta)] or com_vaga[-MAX_INTERESSADOS:]
    propostas = [
        _oferta(LIVRE, atleta, clube, None, clubes, prestigio, luvas, rng)
        for clube in _sortear(interessados, rng)
    ]
    return sorted(propostas, key=lambda p: (-p.salario, p.clube))


def de_renovacao(atleta, clube, rng):
    """No último ano de contrato, o clube procura o atleta."""
    if atleta.contrato_anos > 1 or atleta.emprestimo:
        return None
    salario = _mil(contrato.salario_pedido(atleta, clube, MULTA) * rng.uniform(*FAIXA_RENOVACAO))
    return Proposta(
        RENOVACAO, clube.nome, 0, salario, _mil(salario * rng.uniform(*FAIXA_TETO)),
        _anos(atleta, rng), contrato.papel_esperado(clube, atleta),
    )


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
