"""Desenvolvimento, mercado e contrato do atleta da carreira (regras puras)."""

import re
from pathlib import Path

import pytest

from app.domain import atributos, contrato, propostas_jogador as mercado_do_atleta
from app.domain import desenvolvimento_jogador as dev
from app.domain import posicoes
from app.domain.jogador import Jogador


class Elenco:
    def __init__(self, nivel):
        self.jogadores = [Jogador("Colega", 25, posicoes.SETOR["Meia central"], nivel)]


def _atleta(nivel=66, potencial=82, idade=18, funcao="Meia central", energia=90, **campos):
    j = Jogador("Atleta Curva", idade, posicoes.SETOR[funcao], nivel, potencial=potencial,
                funcao=funcao, carreira_jogador_id=1, **campos)
    j.atributos_bonus = {a: nivel - v for a, v in atributos.base(j).items()}
    j.energia = energia
    return j


def _nivel(j):
    return dev.nivel(atributos.exatos(j), j.funcao)


def _temporada(j, minutos=90, foco=None, energia=90, elenco=68):
    inicio = _nivel(j)
    for _ in range(38):
        j.energia = energia
        if foco:
            dev.treinar(j, foco)
        dev.passar_rodada(j, Elenco(elenco), minutos, energia)
    return _nivel(j) - inicio


def test_pesos_somam_um_e_sao_os_da_tela():
    assert set(dev.PESOS) == set(posicoes.SETOR) | {"Goleiro"}
    texto = (Path(__file__).parents[3] / "frontend/js/carreira-jogador.js").read_text()
    tela = texto[texto.index("const PESOS"):texto.index("const INICIAIS")]
    for funcao, pesos in dev.PESOS.items():
        assert sum(pesos.values()) == pytest.approx(1)
        valores = re.search(rf'"{funcao}": \[([^\]]+)\]', tela).group(1)
        assert [float(v) for v in valores.split(",")] == list(pesos.values())


def test_nivel_vem_dos_atributos_e_nada_salta():
    j = _atleta()
    for _ in range(200):
        antes, nivel = atributos.exatos(j), j.overall
        dev.treinar(j, "passe")
        depois = atributos.exatos(j)
        assert j.overall == dev.nivel_inteiro(depois, j.funcao) and j.overall - nivel in (0, 1)
        assert depois["passe"] >= antes["passe"]
        for a in set(antes) - {"passe"}:
            assert depois[a] == pytest.approx(antes[a], abs=1e-3)
    assert j.overall > 66


def test_treinar_jogar_e_descansar_fazem_diferenca():
    parado, treinado = _temporada(_atleta()), _temporada(_atleta(), foco="passe")
    assert 1.5 < parado < 4 and parado + 1 < treinado < 7
    assert _temporada(_atleta(), minutos=0) < parado
    assert _temporada(_atleta(), foco="passe", energia=35) < treinado
    assert _temporada(_atleta(), elenco=80) > parado


def test_treinar_rende_parecido_em_todas_as_posicoes():
    for funcao, pesos in dev.PESOS.items():
        foco = max(pesos, key=pesos.get)
        extra = (_temporada(_atleta(funcao=funcao), foco=foco)
                 - _temporada(_atleta(funcao=funcao)))
        assert 1 < extra < 2.5, funcao


def test_curva_cresce_menos_com_a_idade_e_perto_do_potencial():
    ganhos = [_temporada(_atleta(idade=i), foco="passe") for i in (18, 22, 25, 28)]
    assert ganhos == sorted(ganhos, reverse=True) and ganhos[-1] > 0
    assert _temporada(_atleta(80, 82), foco="passe") < ganhos[0] / 3
    j = _atleta(potencial=70)
    for _ in range(9):
        assert _temporada(j, foco="passe") >= 0
    assert 69 <= _nivel(j) < 71.5


def test_potencial_nao_derruba_atributo():
    j = _atleta(72, 70, idade=24)
    assert _temporada(j) == pytest.approx(0) and j.overall == 72


def test_auge_estavel_e_declinio_gradual_e_individual():
    assert 0 <= _temporada(_atleta(76, 76, idade=28)) < 0.5
    quedas = [-_temporada(_atleta(76, 76, idade=i)) for i in (30, 32, 34, 37)]
    assert quedas == sorted(quedas) and 0.3 < quedas[0] and quedas[-1] < 4.5
    veterano = _atleta(76, 76, idade=33)
    assert _temporada(veterano, foco="fisico") > -quedas[1] - 0.6
    valores = atributos.exatos(veterano)
    assert valores["velocidade"] < valores["passe"]
    assert _temporada(_atleta(76, 76, idade=31, funcao="Goleiro")) >= 0
    assert len({round(dev._longevidade(n), 2) for n in ("Ana", "Bia", "Caio", "Davi")}) > 1


def test_virada_so_faz_aniversario():
    j = _atleta(70, 82, idade=20)
    j.overall, j.potencial, j.idade = 77, 79, 21      # o que a virada do mundo fez
    dev.virar_ano(j, 20, 70, 82)
    assert (j.idade, j.overall, j.potencial) == (21, 70, 82)
    dev.virar_ano(j, 31, 70, 74)
    assert (j.idade, j.potencial) == (32, 70)


def test_renovacao_automatica_atualiza_multa_e_anda_ate_o_mercado():
    j = _atleta(74, 84, idade=20)
    referencia = j.salario_referencia()
    j.assinar_contrato(1, 69_000, 276_000)
    mercado_do_atleta.renovar_sozinho(j)
    assert 69_000 < j.salario < referencia
    assert j.multa_rescisoria == contrato.valor_multa(j, "3x") > 276_000
    assert j.contrato_anos == 4      # a virada desconta uma
    j.salario = referencia * 3
    mercado_do_atleta.renovar_sozinho(j)
    assert j.salario == pytest.approx(referencia * 3 * 0.8, abs=1_000)


def test_clube_antecipa_a_renovacao_so_com_salario_defasado():
    clube = type("Clube", (), {"nome": "X"})
    j = _atleta()
    j.assinar_contrato(3, j.salario_referencia(), None)
    j.partidas = 20
    assert mercado_do_atleta.de_renovacao(j, clube, None) is None
