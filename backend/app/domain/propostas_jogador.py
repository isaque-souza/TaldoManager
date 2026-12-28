"""Propostas de contrato para o atleta da carreira.

O mercado é o mesmo do Manager: preço, vaga no elenco, papel e salário saem
de `mercado`, `ofertas`, `contrato` e `vontade`. Aqui só se decide quem
procura o atleta e como o clube reage quando ele pede mais.

O sorteio usa um gerador próprio (`semente`), como as ofertas da CPU: não
mexe na corrente de RNG das partidas.
"""

import random
from dataclasses import dataclass

from app.domain import contrato, mercado, ofertas, vontade

TRANSFERENCIA, RENOVACAO = "transferencia", "renovacao"
MULTA = "3x"
MAX_INTERESSADOS = 3
CANDIDATOS = 8                   # sorteia entre os de mais prestígio
CHANCE_BASE = 0.55               # de aparecer alguém, por janela
CHANCE_BOA_FASE = 0.85           # 10 jogos ou mais com nota 7
JOGOS_BOA_FASE, NOTA_BOA_FASE = 10, 7.0
FAIXA_CHEGADA = (0.95, 1.10)     # sobre o que o atleta pediria
FAIXA_RENOVACAO = (0.92, 1.02)
FAIXA_TETO = (1.05, 1.20)        # até onde o clube vai, sem dizer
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


def motivo_impossivel(atleta, atual, comprador, preco):
    """Por que o negócio não pode sair agora (None = pode)."""
    if mercado.sao_rivais(atual, comprador):
        return f"{atual.nome} não negocia com o rival"
    return (mercado.motivo_saida_bloqueada(atual, atleta)
            or mercado.motivo_entrada_bloqueada(comprador, preco))


def de_transferencia(atleta, atual, clubes, rng, chance):
    """As propostas de uma janela: de 0 a `MAX_INTERESSADOS`."""
    if rng.random() >= chance:
        return []
    prestigio = vontade.prestigio(clubes)
    interessados = []
    for clube in clubes:
        if clube is atual or not ofertas._precisa(clube, atleta):
            continue
        preco = mercado.preco_pedido(atleta, atual, clube)
        if motivo_impossivel(atleta, atual, clube, preco) is None:
            interessados.append((clube, preco))
    interessados.sort(key=lambda c: (-prestigio[c[0].nome], c[0].nome))
    interessados = interessados[:CANDIDATOS]
    if not interessados:
        return []
    quantos = rng.randint(1, min(MAX_INTERESSADOS, len(interessados)))
    propostas = []
    for clube, preco in rng.sample(interessados, quantos):
        papel = contrato.papel_esperado(clube, atleta)
        interesse = vontade.interesse(atleta, clube, atual, clubes, prestigio)
        pedido = contrato.salario_pedido_chegada(
            atleta, clube, atual, MULTA, papel, interesse)
        salario = _mil(pedido * rng.uniform(*FAIXA_CHEGADA))
        propostas.append(Proposta(
            TRANSFERENCIA, clube.nome, preco, salario,
            _mil(salario * rng.uniform(*FAIXA_TETO)), _anos(atleta, rng), papel,
            ", ".join(interesse.motivos[:2]) or None,
        ))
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
