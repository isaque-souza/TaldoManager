"""Identidade persistente de uma carreira de atleta."""

import json


def criar(conn, *, nome, idade, nacionalidade, pe_dominante, posicao, funcao,
          secundarias, potencial, clube, seed, criada_em):
    cur = conn.execute(
        """
        INSERT INTO carreira_jogador
            (nome, idade_inicial, nacionalidade, pe_dominante, posicao,
             funcao, secundarias, potencial, seed, clube_inicial, clube_atual,
             criada_em)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (nome, idade, nacionalidade, pe_dominante, posicao, funcao,
         json.dumps(list(secundarias), ensure_ascii=False), potencial, seed,
         clube, clube, criada_em),
    )
    return cur.lastrowid


def buscar(conn, carreira_id):
    return conn.execute(
        "SELECT * FROM carreira_jogador WHERE id = ?", (carreira_id,)
    ).fetchone()


def definir_ultimo_treino(conn, carreira_id, dia):
    conn.execute(
        "UPDATE carreira_jogador SET ultimo_treino = ? WHERE id = ?",
        (dia, carreira_id),
    )


def definir_bem_estar(conn, carreira_id, valor):
    conn.execute(
        "UPDATE carreira_jogador SET bem_estar = ? WHERE id = ?",
        (max(0, min(100, int(valor))), carreira_id),
    )


def atualizar_clube(conn, carreira_id, clube):
    conn.execute(
        "UPDATE carreira_jogador SET clube_atual = ? WHERE id = ?",
        (clube, carreira_id),
    )


def pedir_emprestimo(conn, carreira_id, duracao):
    """`duracao` None desfaz o pedido."""
    conn.execute(
        "UPDATE carreira_jogador SET quer_emprestimo = ? WHERE id = ?",
        (duracao, carreira_id),
    )


def aposentar(conn, carreira_id, dia, clube):
    conn.execute(
        "UPDATE carreira_jogador SET estado = 'aposentado', aposentou_em = ?, clube_atual = ? WHERE id = ?",
        (dia, clube, carreira_id),
    )


def apagar(conn, carreira_id):
    conn.execute("DELETE FROM carreira_jogador WHERE id = ?", (carreira_id,))


def registrar_treino(conn, *, carreira_id, simulacao_id, jogador_id, dia,
                     foco, antes, depois, energia, ganho=0):
    conn.execute(
        """
        INSERT INTO treino_jogador
            (carreira_jogador_id, simulacao_id, jogador_id, data, foco,
             atributo_antes, atributo_depois, energia_depois, ganho)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (carreira_id, simulacao_id, jogador_id, dia, foco, antes, depois,
         energia, ganho),
    )


def listar_treinos(conn, carreira_id, limite=8):
    return conn.execute(
        """
        SELECT data, foco, atributo_antes, atributo_depois, energia_depois, ganho
        FROM treino_jogador
        WHERE carreira_jogador_id = ?
        ORDER BY data DESC, id DESC
        LIMIT ?
        """,
        (carreira_id, limite),
    ).fetchall()
