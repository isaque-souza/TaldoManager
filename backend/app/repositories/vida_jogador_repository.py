"""Persistência da agenda pessoal, carteira e patrimônio do atleta."""

import json


def garantir_carteira(conn, carreira_id, agora):
    conn.execute(
        "INSERT OR IGNORE INTO carteira_jogador (carreira_jogador_id, saldo, atualizada_em) VALUES (?, 0, ?)",
        (carreira_id, agora),
    )
    return conn.execute(
        "SELECT * FROM carteira_jogador WHERE carreira_jogador_id = ?",
        (carreira_id,),
    ).fetchone()


def lancar(conn, *, carreira_id, simulacao_id, data, tipo, categoria,
           descricao, valor, agora):
    """Grava um movimento com saldo corrente e devolve o saldo atualizado."""
    carteira = garantir_carteira(conn, carreira_id, agora)
    delta = valor if tipo == "entrada" else -valor
    saldo = carteira["saldo"] + delta
    conn.execute(
        """
        INSERT INTO movimento_financeiro_jogador
            (carreira_jogador_id, simulacao_id, data, tipo, categoria,
             descricao, valor, saldo_apos)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (carreira_id, simulacao_id, data, tipo, categoria,
         descricao, valor, saldo),
    )
    conn.execute(
        "UPDATE carteira_jogador SET saldo = ?, atualizada_em = ? WHERE carreira_jogador_id = ?",
        (saldo, agora, carreira_id),
    )
    return saldo


def carteira(conn, carreira_id):
    return conn.execute(
        "SELECT * FROM carteira_jogador WHERE carreira_jogador_id = ?",
        (carreira_id,),
    ).fetchone()


def movimentos(conn, carreira_id, limite=12):
    return conn.execute(
        """
        SELECT data, tipo, categoria, descricao, valor, saldo_apos
        FROM movimento_financeiro_jogador
        WHERE carreira_jogador_id = ?
        ORDER BY data DESC, id DESC
        LIMIT ?
        """,
        (carreira_id, limite),
    ).fetchall()


def tem_folha_do_mes(conn, carreira_id, mes):
    return conn.execute(
        """
        SELECT 1 FROM movimento_financeiro_jogador
        WHERE carreira_jogador_id = ? AND categoria = 'salario' AND data = ?
        LIMIT 1
        """,
        (carreira_id, mes),
    ).fetchone() is not None


def criar_atividade(conn, *, carreira_id, simulacao_id, data, inicio_minuto,
                    duracao_minutos, atividade, foco, criada_em):
    cur = conn.execute(
        """
        INSERT INTO agenda_jogador
            (carreira_jogador_id, simulacao_id, data, inicio_minuto,
             duracao_minutos, atividade, foco, criada_em)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (carreira_id, simulacao_id, data, inicio_minuto, duracao_minutos,
         atividade, foco, criada_em),
    )
    return cur.lastrowid


def atividades(conn, carreira_id, inicio, fim):
    return conn.execute(
        """
        SELECT * FROM agenda_jogador
        WHERE carreira_jogador_id = ? AND data BETWEEN ? AND ?
        ORDER BY data, inicio_minuto, id
        """,
        (carreira_id, inicio, fim),
    ).fetchall()


def atividades_pendentes(conn, carreira_id, ate):
    """As agendadas até o dia `ate` (inclusive), na ordem em que acontecem."""
    return conn.execute(
        """
        SELECT * FROM agenda_jogador
        WHERE carreira_jogador_id = ? AND data <= ? AND estado = 'agendada'
        ORDER BY data, inicio_minuto, id
        """,
        (carreira_id, ate),
    ).fetchall()


def encerrar_atividade(conn, atividade_id, estado, resultado, encerrada_em):
    """Conclui ou cancela uma atividade agendada. False se ela já tinha sido
    encerrada (os efeitos não podem valer duas vezes)."""
    cur = conn.execute(
        """
        UPDATE agenda_jogador
        SET estado = ?, resultado = ?, concluida_em = ?
        WHERE id = ? AND estado = 'agendada'
        """,
        (estado, json.dumps(resultado, ensure_ascii=False), encerrada_em,
         atividade_id),
    )
    return cur.rowcount == 1


def remover_atividade(conn, carreira_id, atividade_id):
    """O atleta desmarcou: a linha sai e o horário fica livre de novo."""
    cur = conn.execute(
        """
        DELETE FROM agenda_jogador
        WHERE id = ? AND carreira_jogador_id = ? AND estado = 'agendada'
        """,
        (atividade_id, carreira_id),
    )
    return cur.rowcount == 1


def cancelar_pendentes(conn, carreira_id, motivo, agora):
    """No fim da temporada, o que sobrou na agenda cai."""
    conn.execute(
        """
        UPDATE agenda_jogador
        SET estado = 'cancelada', resultado = ?, concluida_em = ?
        WHERE carreira_jogador_id = ? AND estado = 'agendada'
        """,
        (json.dumps({"motivo": motivo}, ensure_ascii=False), agora, carreira_id),
    )


def contar_concluidas(conn, carreira_id, atividade):
    return conn.execute(
        """
        SELECT COUNT(*) FROM agenda_jogador
        WHERE carreira_jogador_id = ? AND atividade = ? AND estado = 'concluida'
        """,
        (carreira_id, atividade),
    ).fetchone()[0]


def encerradas_recentes(conn, carreira_id, limite=6):
    return conn.execute(
        """
        SELECT * FROM agenda_jogador
        WHERE carreira_jogador_id = ? AND estado != 'agendada'
        ORDER BY data DESC, inicio_minuto DESC, id DESC
        LIMIT ?
        """,
        (carreira_id, limite),
    ).fetchall()


def patrimonio(conn, carreira_id):
    return conn.execute(
        """
        SELECT id, categoria, descricao, valor_atual, adquirido_em, vendido_em
        FROM patrimonio_jogador
        WHERE carreira_jogador_id = ?
        ORDER BY adquirido_em DESC, id DESC
        """,
        (carreira_id,),
    ).fetchall()
