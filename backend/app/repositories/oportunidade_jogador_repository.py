"""Propostas de contrato e entrevistas do atleta da carreira."""

import json


def criar_proposta(conn, *, carreira_id, simulacao_id, rodada, proposta, data):
    conn.execute(
        """
        INSERT INTO proposta_jogador
            (carreira_jogador_id, simulacao_id, rodada, tipo, clube, valor,
             salario, salario_teto, anos, papel, interesse, duracao, parte_salario,
             recebida_em)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (carreira_id, simulacao_id, rodada, proposta.tipo, proposta.clube,
         proposta.valor, proposta.salario, proposta.salario_teto,
         proposta.anos, proposta.papel, proposta.interesse, proposta.duracao,
         proposta.parte, data),
    )


def proposta(conn, simulacao_id, proposta_id):
    return conn.execute(
        "SELECT * FROM proposta_jogador WHERE simulacao_id = ? AND id = ?",
        (simulacao_id, proposta_id),
    ).fetchone()


def propostas(conn, simulacao_id):
    return conn.execute(
        """
        SELECT * FROM proposta_jogador WHERE simulacao_id = ?
        ORDER BY estado = 'aberta' DESC, id DESC
        """,
        (simulacao_id,),
    ).fetchall()


def encerrar_proposta(conn, proposta_id, estado, data):
    """False se ela já não estava aberta."""
    return conn.execute(
        """
        UPDATE proposta_jogador SET estado = ?, respondida_em = ?
        WHERE id = ? AND estado = 'aberta'
        """,
        (estado, data, proposta_id),
    ).rowcount == 1


def registrar_pedido(conn, proposta_id, salario):
    conn.execute(
        "UPDATE proposta_jogador SET negociada = 1, salario = ? WHERE id = ?",
        (salario, proposta_id),
    )


def expirar_propostas(conn, simulacao_id, data, menos=None):
    """`menos`: um tipo que continua valendo."""
    conn.execute(
        """
        UPDATE proposta_jogador SET estado = 'expirada', respondida_em = ?
        WHERE simulacao_id = ? AND estado = 'aberta' AND tipo IS NOT ?
        """,
        (data, simulacao_id, menos),
    )


def houve_na_rodada(conn, simulacao_id, rodada, tipo):
    return conn.execute(
        """
        SELECT 1 FROM proposta_jogador
        WHERE simulacao_id = ? AND rodada = ? AND tipo = ? LIMIT 1
        """,
        (simulacao_id, rodada, tipo),
    ).fetchone() is not None


def minutos_na_temporada(conn, simulacao_id):
    """Os do atleta da carreira nas partidas de liga já gravadas."""
    return conn.execute(
        """
        SELECT COALESCE(SUM(COALESCE(a.saiu_min, 90) - COALESCE(a.entrou_min, 0)), 0)
        FROM atuacao a JOIN jogador j ON j.id = a.jogador_id
        WHERE j.simulacao_id = ? AND j.carreira_jogador_id IS NOT NULL
        """,
        (simulacao_id,),
    ).fetchone()[0]


def recusou_renovar(conn, simulacao_id):
    return conn.execute(
        """
        SELECT 1 FROM proposta_jogador
        WHERE simulacao_id = ? AND tipo = 'renovacao' AND estado = 'recusada' LIMIT 1
        """,
        (simulacao_id,),
    ).fetchone() is not None


def criar_entrevista(conn, *, carreira_id, simulacao_id, tema, contexto, data):
    conn.execute(
        """
        INSERT INTO entrevista_jogador
            (carreira_jogador_id, simulacao_id, tema, contexto, criada_em)
        VALUES (?, ?, ?, ?, ?)
        """,
        (carreira_id, simulacao_id, tema,
         json.dumps(contexto, ensure_ascii=False), data),
    )


def entrevista_aberta(conn, simulacao_id):
    return conn.execute(
        """
        SELECT * FROM entrevista_jogador
        WHERE simulacao_id = ? AND estado = 'aberta' ORDER BY id DESC LIMIT 1
        """,
        (simulacao_id,),
    ).fetchone()


def encerrar_entrevista(conn, entrevista_id, resposta, data):
    return conn.execute(
        """
        UPDATE entrevista_jogador SET estado = 'respondida', resposta = ?, respondida_em = ?
        WHERE id = ? AND estado = 'aberta'
        """,
        (resposta, data, entrevista_id),
    ).rowcount == 1


def expirar_entrevistas(conn, simulacao_id, data):
    conn.execute(
        """
        UPDATE entrevista_jogador SET estado = 'expirada', respondida_em = ?
        WHERE simulacao_id = ? AND estado = 'aberta'
        """,
        (data, simulacao_id),
    )
