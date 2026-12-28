"""Entrevistas do atleta: a imprensa procura por causa do que aconteceu.

Cada resposta troca um pouco de fama por bem-estar. Fama já pesa no valor de
mercado e na torcida (`app.domain.fama`); bem-estar, no rendimento.
"""

import random

CHANCE_APOS_JOGO = 0.35
NOTA_DESTAQUE, NOTA_CRITICA = 7.5, 5.8

TEMAS = {
    "destaque": {
        "pergunta": "Você foi um dos nomes do jogo contra o {adversario}. O que fez a diferença?",
        "respostas": {
            "grupo": ("O mérito é do grupo todo", 0, 2),
            "trabalho": ("É fruto do que treino todos os dias", 1, 0),
            "estrela": ("Eu decido jogos, é para isso que estou aqui", 2, -2),
        },
    },
    "critica": {
        "pergunta": "A atuação contra o {adversario} ficou abaixo do esperado. O que aconteceu?",
        "respostas": {
            "assumir": ("Joguei mal e vou trabalhar para melhorar", 1, -1),
            "virar": ("Já passou, minha cabeça está no próximo jogo", 0, 2),
            "rebater": ("Quem critica não entende de futebol", 2, -3),
        },
    },
    "banco": {
        "pergunta": "Você não entrou em campo contra o {adversario}. Como está lidando com isso?",
        "respostas": {
            "paciencia": ("Respeito a escolha e sigo trabalhando", 0, 2),
            "pronto": ("Estou pronto, é só me chamarem", 1, 0),
            "cobrar": ("Eu merecia estar jogando", 2, -2),
        },
    },
    "sondagem": {
        "pergunta": "Há clubes interessados em você. Pensa em sair do {clube}?",
        "respostas": {
            "foco": ("Minha cabeça está só no {clube}", 0, 2),
            "aberto": ("Meu empresário cuida disso, eu jogo", 1, 0),
            "ambicao": ("Sonho com desafios maiores", 2, -2),
        },
    },
    "pedido_saida": {
        "pergunta": "Você pediu para sair do {clube}. O que diz à torcida?",
        "respostas": {
            "gratidao": ("Sou grato ao {clube} e vou honrar a camisa até o fim", 0, 2),
            "carreira": ("É uma decisão de carreira", 1, 0),
            "critica": ("Aqui eu não tenho o espaço que mereço", 2, -2),
        },
    },
    "livre": {
        "pergunta": "Você está sem clube. O que procura agora?",
        "respostas": {
            "calma": ("Vou escolher com calma, sem pressa", 0, 2),
            "jogar": ("Quero um lugar para jogar", 1, 0),
            "grande": ("Só aceito um projeto à minha altura", 2, -2),
        },
    },
    "volta": {
        "pergunta": "O empréstimo acabou e você está de volta ao {clube}. Vai brigar por vaga?",
        "respostas": {
            "humilde": ("Volto mais maduro e pronto para ajudar", 0, 2),
            "vaga": ("Vim para brigar por posição", 1, 0),
            "titular": ("Voltei para ser titular", 2, -2),
        },
    },
    "apresentacao": {
        "pergunta": "Bem-vindo ao {clube}! O que a torcida pode esperar?",
        "respostas": {
            "entrega": ("Entrega em cada jogo", 0, 2),
            "titulos": ("Vim para conquistar títulos", 1, 0),
            "protagonista": ("Vou ser o protagonista deste time", 2, -2),
        },
    },
}


def semente(carreira_id, temporada, rodada):
    return random.Random(f"entrevista-atleta:{carreira_id}:{temporada}:{rodada}")


def tema_apos_jogo(atuacao, tem_propostas, rng, houve_jogo=True, podia_jogar=True):
    """O tema da vez, ou None. `atuacao`: a linha do atleta no jogo, None se
    ele não entrou. `podia_jogar`: não estava lesionado nem suspenso."""
    if tem_propostas:
        return "sondagem"
    if not houve_jogo or rng.random() >= CHANCE_APOS_JOGO:
        return None
    if atuacao is None:
        return "banco" if podia_jogar else None
    if atuacao["gols"] or atuacao["nota"] >= NOTA_DESTAQUE:
        return "destaque"
    if atuacao["nota"] < NOTA_CRITICA:
        return "critica"
    return None


def montar(tema, contexto):
    """Pergunta e respostas prontas para a tela, com os efeitos à vista."""
    dados = TEMAS[tema]
    return {
        "pergunta": dados["pergunta"].format(**contexto),
        "respostas": [
            {"id": k, "texto": texto.format(**contexto), "fama": fama, "bem_estar": bem_estar}
            for k, (texto, fama, bem_estar) in dados["respostas"].items()
        ],
    }
