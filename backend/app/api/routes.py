"""Rotas HTTP da API do Taldo Manager."""

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.api.schemas import (
    CessaoFeita,
    Mundo,
    NovaCessao,
    CaixaDeEntrada,
    CarreiraDetalhe,
    ClubeComElenco,
    ContratoJogador,
    DecisaoNova,
    PausaNova,
    DecisaoSalva,
    ClubeDetalhe,
    ClubeSeed,
    HealthResponse,
    JogadorDetalhe,
    ContratacaoLivre,
    Mercado,
    NovaSimulacao,
    NovaCarreiraJogador,
    TreinoCarreiraJogador,
    AtividadeDaRotina,
    DecisaoDoAtleta,
    PedidoDoAtleta,
    RespostaEntrevista,
    PartidaDetalhe,
    NovaContratacaoLivre,
    NovaProposta,
    NovaRenovacao,
    NovaContrapropostaOferta,
    OfertaRecusada,
    RespostaContrapropostaOferta,
    NovoPlano,
    PlanoEdicao,
    Planos,
    OfertasJogador,
    RespostaProposta,
    RespostaRenovacao,
    PosJogo,
    PreJogo,
    RodadaAoVivo,
    ProximaRodada,
    RodadaDecisao,
    RodadaJogada,
    SimulacaoCriada,
    SimulacaoResponse,
    SimulacaoResumo,
    Tatica,
    TemporadaCriada,
    TransferenciaResultado,
    MomentoPartida,
    Marketing,
    Copa,
    Estadio,
    NovaObra,
    NovoIngresso,
    Calendario,
    Base,
    IndicadoTrazido,
    NovaMissao,
    NovoNivelBase,
    PeneiraFeita,
    Promovido,
    Olheiro,
    NovoNivelOlheiro,
    NovoRelatorio,
    RelatorioPedido,
    NovaCampanha,
    Transmissao,
    NovaListaTransferencia,
    ListaTransferencia,
    Dispensa,
    NegociacaoDetalhe,
    NovoContratoChegada,
    RespostaContrato,
    NovoPapel,
    PapelDefinido,
    HistoricoTransferencias,
    Observados,
    NovoObservado,
    ObservadoMarcado,
    NovoEmprestimo,
    RespostaEmprestimo,
    OpcaoExercida,
)
from app.domain.contrato import ContratoInvalido
from app.domain.mercado import TransferenciaInvalida
from app.services import (
    calendario_service,
    carreira_service,
    carreira_jogador_service,
    carreira_jogador_temporada_service,
    rotina_jogador_service,
    oportunidade_jogador_service,
    contrato_service,
    copa_service,
    emprestimo_service,
    escalacao_service,
    estadio_service,
    marketing_service,
    mensagem_service,
    mercado_service,
    observado_service,
    base_service,
    olheiro_base_service,
    olheiro_service,
    relatorio_service,
    plano_service,
    pos_jogo_service,
    simulacao_service,
    temporada_service,
    transmissao_service,
)
from app.api.contas import id_do_usuario
from app.services import conta_service
from app.services.carreira_service import CarreiraInvalida
from app.services.carreira_jogador_service import CarreiraJogadorInvalida
from app.services.conta_service import LimiteDeJogos
from app.services.estadio_service import IngressoInvalido, ObraInvalida
from app.services.marketing_service import CampanhaInvalida
from app.services.base_service import AcaoInvalida
from app.services.olheiro_service import TrocaInvalida
from app.services.relatorio_service import PedidoInvalido
from app.services.plano_service import PlanoInvalido
from app.services.pos_jogo_service import SemJogo
from app.services.temporada_service import PartidaEmAndamento, TemporadaConcluida
from app.services.transmissao_service import TransmissaoInvalida
from scripts import mundos
from scripts.data_loader import MUNDO_PADRAO, todas_as_ligas

router = APIRouter()

_SEED_DESC = (
    "Semente aleatoria. Com o mesmo seed a simulacao e reproduzivel; "
    "sem seed cada chamada roda uma temporada nova."
)
_CLUBE_DESC = (
    "Nome do clube que o usuario 'dirige'. So esse clube usa a tatica "
    "escolhida; os outros seguem neutros. Omitir = temporada neutra."
)
_TATICA_DESC = "Postura do clube dirigido (ignorada sem 'clube')."


def _erro_de_valor(e):
    return HTTPException(status_code=400, detail=str(e))


def _mundo_pedido(mundo):
    """O mundo de jogo novo (v2.7): o pedido ou o padrão. 400 se não existir."""
    mundo = mundo or MUNDO_PADRAO
    if not mundos.existe(mundo):
        raise HTTPException(status_code=400, detail=f"O mundo '{mundo}' não existe")
    return mundo


@router.get("/mundos", response_model=list[Mundo], tags=["infra"])
def listar_mundos():
    """As versões das seeds instaladas (v2.7). Cada save joga para sempre no
    mundo em que nasceu; `padrao` é o de jogo novo."""
    resposta = []
    for mundo in mundos.ids():
        m = mundos.manifesto(mundo)
        resposta.append({
            "id": m["id"], "nome": m["nome"], "criado_em": m["criado_em"],
            "base": m["base"], "padrao": mundo == MUNDO_PADRAO,
            "ligas": [{"id": liga, **dados} for liga, dados in m["ligas"].items()],
            "totais": m["totais"],
        })
    return resposta


@router.get("/health", response_model=HealthResponse, tags=["infra"])
def health():
    return {"status": "ok"}


@router.get("/clubes", response_model=list[ClubeSeed], tags=["infra"])
def listar_clubes(mundo: str | None = Query(default=None)):
    """Os clubes do seed, de todas as ligas (v1.6) do mundo (v2.7; sem
    dizer, o de jogo novo) — para o usuário escolher qual dirigir."""
    mundo = _mundo_pedido(mundo)
    return simulacao_service.listar_clubes(todas_as_ligas(mundo), mundo)


@router.get("/clubes/{nome}", response_model=ClubeComElenco, tags=["infra"])
def obter_clube_do_seed(nome: str, mundo: str | None = Query(default=None)):
    """Elenco e formações disponíveis — para montar a escalação."""
    clube = simulacao_service.elenco_do_clube(nome, _mundo_pedido(mundo))
    if clube is None:
        raise HTTPException(status_code=404, detail="Clube não encontrado")
    return clube


@router.get("/simulacao", response_model=SimulacaoResponse, tags=["simulacao"])
def simulacao_rapida(
    seed: int | None = Query(default=None, description=_SEED_DESC),
    clube: str | None = Query(default=None, description=_CLUBE_DESC),
    tatica: Tatica = Query(default="equilibrado", description=_TATICA_DESC),
    formacao: str | None = Query(default=None),
):
    """Roda uma temporada e devolve o resultado sem salvar (modo rápido)."""
    try:
        return simulacao_service.simular_temporada(
            seed=seed, clube_usuario=clube, tatica=tatica, formacao=formacao
        )
    except ValueError as e:
        raise _erro_de_valor(e) from e


@router.get("/simulacoes", response_model=list[SimulacaoResumo], tags=["simulacoes"])
def listar_simulacoes(usuario: int | None = Depends(id_do_usuario)):
    """Lista os saves do técnico, do jogado por último para o mais antigo."""
    return simulacao_service.listar_simulacoes(usuario)


@router.post(
    "/simulacoes",
    response_model=SimulacaoCriada,
    status_code=201,
    tags=["simulacoes"],
)
def criar_simulacao(
    cfg: NovaSimulacao | None = None,
    usuario: int | None = Depends(id_do_usuario),
):
    """Roda uma temporada, salva no banco e devolve o id.

    Corpo JSON opcional: `seed`, `clube`, `tatica`, `formacao`, `xi`
    (nomes do XI titular preferido). Sem corpo, roda uma temporada neutra.

    `modo="rodada_a_rodada"` cria um save em andamento (parado antes da
    rodada 1, exige `clube`) — avance com `POST /simulacoes/{id}/rodadas`.
    """
    cfg = cfg or NovaSimulacao()
    try:
        conta_service.exigir_vaga_de_jogo(usuario)
    except LimiteDeJogos as e:
        raise HTTPException(
            status_code=409,
            detail=f"Limite de {conta_service.LIMITE_JOGOS} jogos por conta: "
                   "apague um para começar outro",
        ) from e
    # o mundo do save (v2.7) e todas as ligas dele (v1.6), na ordem das tabelas
    mundo = _mundo_pedido(cfg.mundo)
    todas = todas_as_ligas(mundo)
    ligas = tuple(l for l in todas if l in (cfg.ligas or todas))
    if not ligas:
        raise HTTPException(status_code=400, detail=f"Nenhuma dessas ligas existe no mundo '{mundo}'")
    try:
        if cfg.modo == "rodada_a_rodada":
            sim_id = temporada_service.iniciar(
                seed=cfg.seed,
                clube_usuario=cfg.clube,
                tatica=cfg.tatica,
                formacao=cfg.formacao,
                xi_preferido=cfg.xi,
                ligas=ligas,
                mundo=mundo,
            )
        else:
            sim_id = simulacao_service.salvar_temporada(
                seed=cfg.seed,
                clube_usuario=cfg.clube,
                tatica=cfg.tatica,
                formacao=cfg.formacao,
                xi_preferido=cfg.xi,
                ligas=ligas,
                mundo=mundo,
            )
    except ValueError as e:
        raise _erro_de_valor(e) from e
    conta_service.definir_dono(sim_id, usuario)
    return {"id": sim_id}


@router.post(
    "/carreiras-jogador",
    response_model=SimulacaoCriada,
    status_code=201,
    tags=["carreira de jogador"],
)
def criar_carreira_jogador(
    dados: NovaCarreiraJogador,
    usuario: int | None = Depends(id_do_usuario),
):
    """Cria o atleta e o contrata para o clube escolhido na largada."""
    try:
        conta_service.exigir_vaga_de_jogo(usuario)
        criada = carreira_jogador_service.iniciar(dados)
    except LimiteDeJogos as e:
        raise HTTPException(
            status_code=409,
            detail=f"Limite de {conta_service.LIMITE_JOGOS} jogos por conta: apague um para começar outro",
        ) from e
    except (ValueError, TypeError) as e:
        raise _erro_de_valor(e) from e
    conta_service.definir_dono(criada["simulacao_id"], usuario)
    return {"id": criada["simulacao_id"]}


@router.get("/carreiras-jogador/oportunidades", tags=["carreira de jogador"])
def oportunidades_por_clube(funcao: str, nivel: int = Query(ge=40, le=99)):
    """Estimativa de espaço em cada clube para um atleta novo."""
    try:
        return carreira_jogador_service.oportunidades_por_clube(funcao, nivel)
    except ValueError as e:
        raise _erro_de_valor(e) from e


@router.get(
    "/simulacoes/{simulacao_id}/carreira-jogador",
    tags=["carreira de jogador"],
)
def ver_carreira_jogador(simulacao_id: int):
    dados = carreira_jogador_service.visao(simulacao_id)
    if dados is None:
        raise HTTPException(status_code=404, detail="Carreira de jogador não encontrada")
    return dados


@router.post(
    "/simulacoes/{simulacao_id}/carreira-jogador/treino",
    tags=["carreira de jogador"],
)
def treinar_jogador(simulacao_id: int, treino: TreinoCarreiraJogador):
    try:
        dados = carreira_jogador_service.treinar(simulacao_id, treino.foco)
    except CarreiraJogadorInvalida as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Carreira de jogador não encontrada")
    return dados


@router.post(
    "/simulacoes/{simulacao_id}/carreira-jogador/rotina",
    status_code=201,
    tags=["carreira de jogador"],
)
def agendar_atividade(simulacao_id: int, dados: AtividadeDaRotina):
    """Marca uma atividade pessoal na semana do atleta."""
    try:
        feito = rotina_jogador_service.agendar(
            simulacao_id, dados.data, dados.hora, dados.atividade, dados.foco
        )
    except CarreiraJogadorInvalida as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if feito is None:
        raise HTTPException(status_code=404, detail="Carreira de jogador não encontrada")
    return carreira_jogador_service.visao(simulacao_id)


@router.delete(
    "/simulacoes/{simulacao_id}/carreira-jogador/rotina/{atividade_id}",
    tags=["carreira de jogador"],
)
def desmarcar_atividade(simulacao_id: int, atividade_id: int):
    try:
        feito = rotina_jogador_service.desmarcar(simulacao_id, atividade_id)
    except CarreiraJogadorInvalida as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if feito is None:
        raise HTTPException(status_code=404, detail="Carreira de jogador não encontrada")
    return carreira_jogador_service.visao(simulacao_id)


@router.post(
    "/simulacoes/{simulacao_id}/carreira-jogador/propostas/{proposta_id}",
    tags=["carreira de jogador"],
)
def responder_proposta_do_atleta(simulacao_id: int, proposta_id: int, dados: DecisaoDoAtleta):
    """Aceita, recusa ou negocia (uma vez) uma proposta de contrato."""
    try:
        resultado = oportunidade_jogador_service.responder_proposta(
            simulacao_id, proposta_id, dados.acao, dados.salario
        )
    except CarreiraJogadorInvalida as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if resultado is None:
        raise HTTPException(status_code=404, detail="Carreira de jogador não encontrada")
    return {**carreira_jogador_service.visao(simulacao_id), "resultado": resultado}


@router.post(
    "/simulacoes/{simulacao_id}/carreira-jogador/pedidos",
    tags=["carreira de jogador"],
)
def pedir_do_atleta(simulacao_id: int, dados: PedidoDoAtleta):
    """Pede para sair ou para ser emprestado, ou desfaz o pedido."""
    try:
        resultado = oportunidade_jogador_service.pedir(
            simulacao_id, dados.tipo, dados.duracao, dados.desfazer
        )
    except CarreiraJogadorInvalida as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if resultado is None:
        raise HTTPException(status_code=404, detail="Carreira de jogador não encontrada")
    return {**carreira_jogador_service.visao(simulacao_id), "resultado": resultado}


@router.post(
    "/simulacoes/{simulacao_id}/carreira-jogador/entrevista/{entrevista_id}",
    tags=["carreira de jogador"],
)
def responder_entrevista_do_atleta(
    simulacao_id: int, entrevista_id: int, dados: RespostaEntrevista
):
    try:
        feito = oportunidade_jogador_service.responder_entrevista(
            simulacao_id, entrevista_id, dados.resposta
        )
    except CarreiraJogadorInvalida as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if feito is None:
        raise HTTPException(status_code=404, detail="Carreira de jogador não encontrada")
    return carreira_jogador_service.visao(simulacao_id)


@router.post(
    "/simulacoes/{simulacao_id}/carreira-jogador/proxima-temporada",
    tags=["carreira de jogador"],
)
def continuar_carreira_jogador(
    simulacao_id: int, usuario: int | None = Depends(id_do_usuario)
):
    try:
        dados = carreira_jogador_temporada_service.proxima_temporada(simulacao_id)
    except CarreiraJogadorInvalida as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Carreira de jogador não encontrada")
    if dados.get("simulacao_id") != simulacao_id:
        conta_service.definir_dono(dados["simulacao_id"], usuario)
    return dados


@router.get(
    "/simulacoes/{simulacao_id}/rodadas/proxima",
    response_model=ProximaRodada,
    tags=["simulacoes"],
)
def obter_proxima_rodada(simulacao_id: int):
    """Confrontos da próxima rodada e a situação do elenco dirigido."""
    dados = temporada_service.proxima_rodada(simulacao_id)
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    dados["calendario"] = calendario_service.ver(simulacao_id)
    return dados


@router.get(
    "/simulacoes/{simulacao_id}/calendario",
    response_model=Calendario,
    tags=["calendario"],
)
def ver_calendario(simulacao_id: int):
    """O dia em que o save está (v2.0): a data, o período da temporada e
    quantos dias faltam para o próximo jogo."""
    dados = calendario_service.ver(simulacao_id)
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


@router.post(
    "/simulacoes/{simulacao_id}/calendario/dia",
    response_model=Calendario,
    tags=["calendario"],
)
def avancar_um_dia(simulacao_id: int):
    """Avança um dia (sem passar do dia do jogo, que precisa ser jogado)."""
    try:
        dados = calendario_service.avancar_dia(simulacao_id)
    except CarreiraJogadorInvalida as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except (TemporadaConcluida, PartidaEmAndamento) as e:
        raise _erro_de_mercado(e) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


@router.post(
    "/simulacoes/{simulacao_id}/calendario/continuar",
    response_model=Calendario,
    tags=["calendario"],
)
def continuar_calendario(simulacao_id: int):
    """Avança até o próximo evento (por enquanto, o dia do próximo jogo)."""
    try:
        dados = calendario_service.continuar(simulacao_id)
    except CarreiraJogadorInvalida as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except (TemporadaConcluida, PartidaEmAndamento) as e:
        raise _erro_de_mercado(e) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


@router.get(
    "/simulacoes/{simulacao_id}/pre-jogo",
    response_model=PreJogo,
    tags=["simulacoes"],
)
def obter_pre_jogo(simulacao_id: int):
    """As duas escalações da partida do técnico na próxima rodada, como o
    motor vai escalar no apito (com a decisão salva). Não grava nada."""
    try:
        dados = temporada_service.pre_jogo(simulacao_id)
    except TemporadaConcluida as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


@router.get(
    "/simulacoes/{simulacao_id}/pos-jogo",
    response_model=PosJogo,
    tags=["simulacoes"],
)
def obter_pos_jogo(simulacao_id: int):
    """O relatório do último jogo do técnico (v2.2): resultado, notas,
    destaques, impacto na tabela e o próximo
    compromisso. Só lê o que a rodada já gravou: não joga nem grava nada."""
    try:
        dados = pos_jogo_service.ver(simulacao_id)
    except SemJogo as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


@router.get(
    "/simulacoes/{simulacao_id}/rodadas/{rodada}/ao-vivo",
    response_model=RodadaAoVivo,
    tags=["simulacoes"],
)
def obter_rodada_ao_vivo(simulacao_id: int, rodada: int):
    """Os jogos de uma rodada já jogada com os gols por minuto (placar dos
    outros jogos na transmissão ao vivo)."""
    dados = simulacao_service.ao_vivo(simulacao_id, rodada)
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


@router.post(
    "/simulacoes/{simulacao_id}/rodadas",
    response_model=RodadaJogada,
    tags=["simulacoes"],
)
def jogar_proxima_rodada(
    simulacao_id: int, decisao: RodadaDecisao | None = None
):
    """Joga a próxima rodada de uma temporada em andamento.

    Corpo JSON opcional (`tatica`, `formacao`, `xi`): o que o técnico muda
    antes da rodada; o que não vier fica como está.
    """
    decisao = decisao or RodadaDecisao()
    try:
        resultado = temporada_service.avancar(
            simulacao_id,
            tatica=decisao.tatica,
            formacao=decisao.formacao,
            xi_preferido=decisao.xi,
            posicionamento=_posicionamento(decisao.posicionamento),
        )
    except (TemporadaConcluida, CarreiraJogadorInvalida) as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except ValueError as e:
        raise _erro_de_valor(e) from e
    if resultado is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return resultado


@router.patch(
    "/simulacoes/{simulacao_id}/decisao",
    response_model=DecisaoSalva,
    tags=["simulacoes"],
)
def salvar_decisao(simulacao_id: int, decisao: RodadaDecisao):
    """Autosave da escalação: grava `tatica`, `formacao` e `xi` para a
    próxima rodada sem jogá-la. O que não vier fica como está."""
    try:
        salva = escalacao_service.salvar_decisao(
            simulacao_id,
            tatica=decisao.tatica,
            formacao=decisao.formacao,
            xi_preferido=decisao.xi,
            posicionamento=_posicionamento(decisao.posicionamento),
        )
    except (TemporadaConcluida, PartidaEmAndamento) as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except ValueError as e:
        raise _erro_de_valor(e) from e
    if salva is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return salva


@router.get(
    "/simulacoes/{simulacao_id}/mercado",
    response_model=Mercado,
    tags=["mercado"],
)
def obter_mercado(
    simulacao_id: int,
    posicao: str | None = Query(None, description="Goleiro, Defesa, Meio-Campo ou Atacante"),
    valor_max: int | None = Query(None, ge=0, description="Só jogadores até este valor"),
):
    """Janela, caixa, o elenco dirigido e os jogadores dos outros clubes."""
    try:
        dados = mercado_service.ver_mercado(simulacao_id, posicao, valor_max)
    except TemporadaConcluida as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


def _erro_de_mercado(e):
    if isinstance(e, TemporadaConcluida):
        return HTTPException(status_code=409, detail=str(e))
    return _erro_de_valor(e)


@router.get(
    "/simulacoes/{simulacao_id}/historico-transferencias",
    response_model=HistoricoTransferencias,
    tags=["mercado"],
)
def obter_historico_transferencias(simulacao_id: int):
    """Compras, vendas, livres e dispensas do seu clube na carreira inteira,
    com o gasto e o arrecadado de cada temporada. Vale também com a
    temporada concluída."""
    dados = mercado_service.historico(simulacao_id)
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


@router.get(
    "/simulacoes/{simulacao_id}/observados",
    response_model=Observados,
    tags=["mercado"],
)
def obter_observados(simulacao_id: int):
    """Os jogadores que você observa, com o que mudou desde que entraram na
    lista e a ficha de compra de cada um."""
    try:
        dados = observado_service.ver(simulacao_id)
    except TemporadaConcluida as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


@router.put(
    "/simulacoes/{simulacao_id}/observados",
    response_model=ObservadoMarcado,
    tags=["mercado"],
)
def marcar_observado(simulacao_id: int, novo: NovoObservado):
    """Põe (`observar: true`) ou tira um jogador da lista, pelo nome. Não
    depende da janela."""
    try:
        feito = observado_service.observar(simulacao_id, novo.nome, novo.observar)
    except (TemporadaConcluida, TransferenciaInvalida) as e:
        raise _erro_de_mercado(e) from e
    if feito is None:
        raise HTTPException(status_code=404, detail="Simulação ou jogador não encontrado")
    return feito


@router.post(
    "/simulacoes/{simulacao_id}/propostas",
    response_model=RespostaProposta,
    tags=["mercado"],
)
def fazer_proposta(simulacao_id: int, proposta: NovaProposta):
    """Proposta de compra por um jogador de outro clube. O clube aceita,
    contrapropõe ou recusa; cobrindo a multa rescisória, não pode recusar."""
    try:
        resposta = mercado_service.propor(
            simulacao_id, proposta.jogador_id, proposta.valor
        )
    except (TemporadaConcluida, PartidaEmAndamento, TransferenciaInvalida) as e:
        raise _erro_de_mercado(e) from e
    if resposta is None:
        raise HTTPException(status_code=404, detail="Simulação ou jogador não encontrado")
    return resposta


@router.post(
    "/simulacoes/{simulacao_id}/emprestimos",
    response_model=RespostaEmprestimo,
    tags=["mercado"],
)
def pedir_emprestimo(simulacao_id: int, pedido: NovoEmprestimo):
    """Pede um jogador de outro clube emprestado (v1.7): duração, parte do
    salário que você paga, taxa e se quer a opção de compra. O clube aceita
    (ele chega na hora), contrapropõe ou recusa."""
    try:
        resposta = emprestimo_service.pedir(
            simulacao_id, pedido.jogador_id, pedido.duracao, pedido.parte_salario,
            pedido.taxa, pedido.opcao,
        )
    except (TemporadaConcluida, PartidaEmAndamento, TransferenciaInvalida) as e:
        raise _erro_de_mercado(e) from e
    if resposta is None:
        raise HTTPException(status_code=404, detail="Simulação ou jogador não encontrado")
    return resposta


@router.post(
    "/simulacoes/{simulacao_id}/emprestimos/ceder",
    response_model=CessaoFeita,
    tags=["mercado"],
)
def ceder_emprestado(simulacao_id: int, pedido: NovaCessao):
    """Empresta um jogador do seu elenco a um clube interessado (v1.7), nos
    termos que ele ofereceu na ficha (`emprestar`)."""
    try:
        feito = emprestimo_service.ceder(
            simulacao_id, pedido.jogador_id, pedido.clube, pedido.duracao,
        )
    except (TemporadaConcluida, PartidaEmAndamento, TransferenciaInvalida) as e:
        raise _erro_de_mercado(e) from e
    if feito is None:
        raise HTTPException(status_code=404, detail="Simulação ou jogador não encontrado")
    return feito


@router.post(
    "/simulacoes/{simulacao_id}/emprestimos/{emprestimo_id}/opcao",
    response_model=OpcaoExercida,
    tags=["mercado"],
)
def exercer_opcao(simulacao_id: int, emprestimo_id: int):
    """Exerce a opção de compra de um empréstimo (em qualquer rodada): o
    valor fica travado e falta o contrato com o jogador
    (`/negociacoes/{id}/contrato`)."""
    try:
        feito = emprestimo_service.exercer_opcao(simulacao_id, emprestimo_id)
    except (TemporadaConcluida, PartidaEmAndamento, TransferenciaInvalida) as e:
        raise _erro_de_mercado(e) from e
    if feito is None:
        raise HTTPException(status_code=404, detail="Simulação ou empréstimo não encontrado")
    return feito


@router.post(
    "/simulacoes/{simulacao_id}/livres/contratar",
    response_model=ContratacaoLivre,
    tags=["mercado"],
)
def contratar_livre(simulacao_id: int, contratacao: NovaContratacaoLivre):
    """Abre a negociação com um jogador sem clube: sem transferência, só as
    luvas; o contrato vem na etapa 2 (`/negociacoes/{id}/contrato`)."""
    try:
        feita = mercado_service.contratar_livre(simulacao_id, contratacao.nome)
    except (TemporadaConcluida, PartidaEmAndamento, TransferenciaInvalida) as e:
        raise _erro_de_mercado(e) from e
    if feita is None:
        raise HTTPException(status_code=404, detail="Simulação ou jogador livre não encontrado")
    return feita


@router.get(
    "/simulacoes/{simulacao_id}/negociacoes/{negociacao_id}",
    response_model=NegociacaoDetalhe,
    tags=["mercado"],
)
def obter_negociacao(simulacao_id: int, negociacao_id: int):
    """Uma contratação em andamento: o que dá para oferecer ao jogador."""
    try:
        dados = mercado_service.ver_negociacao(simulacao_id, negociacao_id)
    except (TemporadaConcluida, TransferenciaInvalida) as e:
        raise _erro_de_mercado(e) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Negociação não encontrada")
    return dados


@router.post(
    "/simulacoes/{simulacao_id}/negociacoes/{negociacao_id}/contrato",
    response_model=RespostaContrato,
    tags=["mercado"],
)
def propor_contrato(simulacao_id: int, negociacao_id: int, proposta: NovoContratoChegada):
    """Etapa 2: o contrato oferecido ao jogador (salário, anos, multa e
    papel). Aceito, a transferência acontece; na 3ª recusa ele desiste."""
    try:
        r = mercado_service.propor_contrato(
            simulacao_id, negociacao_id, proposta.salario, proposta.anos,
            proposta.multa, proposta.papel,
        )
    except (TemporadaConcluida, PartidaEmAndamento, TransferenciaInvalida, ContratoInvalido) as e:
        raise _erro_de_mercado(e) from e
    if r is None:
        raise HTTPException(status_code=404, detail="Negociação não encontrada")
    return r


@router.get(
    "/simulacoes/{simulacao_id}/jogadores/{jogador_id}/ofertas",
    response_model=OfertasJogador,
    tags=["mercado"],
)
def obter_ofertas(simulacao_id: int, jogador_id: int):
    """As ofertas que a CPU fez por um jogador do seu elenco nesta janela."""
    try:
        dados = mercado_service.ofertas(simulacao_id, jogador_id)
    except (TemporadaConcluida, PartidaEmAndamento, TransferenciaInvalida) as e:
        raise _erro_de_mercado(e) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação ou jogador não encontrado")
    return dados


def _resposta_oferta(chamada):
    try:
        feito = chamada()
    except (TemporadaConcluida, PartidaEmAndamento, TransferenciaInvalida) as e:
        raise _erro_de_mercado(e) from e
    if feito is None:
        raise HTTPException(status_code=404, detail="Simulação ou oferta não encontrada")
    return feito


@router.post(
    "/simulacoes/{simulacao_id}/ofertas/{oferta_id}/aceitar",
    response_model=TransferenciaResultado,
    tags=["mercado"],
)
def aceitar_oferta(simulacao_id: int, oferta_id: int):
    """Aceita a oferta de um clube: a venda acontece na hora."""
    return _resposta_oferta(lambda: mercado_service.aceitar_oferta(simulacao_id, oferta_id))


@router.post(
    "/simulacoes/{simulacao_id}/ofertas/{oferta_id}/recusar",
    response_model=OfertaRecusada,
    tags=["mercado"],
)
def recusar_oferta(simulacao_id: int, oferta_id: int):
    return _resposta_oferta(lambda: mercado_service.recusar_oferta(simulacao_id, oferta_id))


@router.post(
    "/simulacoes/{simulacao_id}/ofertas/{oferta_id}/contraproposta",
    response_model=RespostaContrapropostaOferta,
    tags=["mercado"],
)
def contrapropor_oferta(simulacao_id: int, oferta_id: int, pedido: NovaContrapropostaOferta):
    """Pede mais, uma vez só: o clube aceita (a venda fecha pelo pedido) ou
    retira a oferta."""
    return _resposta_oferta(
        lambda: mercado_service.contrapropor_oferta(simulacao_id, oferta_id, pedido.valor)
    )


@router.put(
    "/simulacoes/{simulacao_id}/jogadores/{jogador_id}/a-venda",
    response_model=ListaTransferencia,
    tags=["elenco"],
)
def marcar_a_venda(simulacao_id: int, jogador_id: int, lista: NovaListaTransferencia):
    """Põe ou tira um jogador do seu elenco da lista de transferências."""
    try:
        feito = mercado_service.marcar_a_venda(simulacao_id, jogador_id, lista.a_venda)
    except (TemporadaConcluida, PartidaEmAndamento, TransferenciaInvalida) as e:
        raise _erro_de_mercado(e) from e
    if feito is None:
        raise HTTPException(status_code=404, detail="Simulação ou jogador não encontrado")
    return feito


@router.put(
    "/simulacoes/{simulacao_id}/jogadores/{jogador_id}/papel",
    response_model=PapelDefinido,
    tags=["elenco"],
)
def definir_papel(simulacao_id: int, jogador_id: int, novo: NovoPapel):
    """Muda o papel prometido (titular, rotacao, promessa ou reserva).
    Rebaixar deixa o jogador incomodado; promover, contente."""
    try:
        feito = mercado_service.definir_papel(simulacao_id, jogador_id, novo.papel)
    except (TemporadaConcluida, PartidaEmAndamento, TransferenciaInvalida) as e:
        raise _erro_de_mercado(e) from e
    if feito is None:
        raise HTTPException(status_code=404, detail="Simulação ou jogador não encontrado")
    return feito


@router.post(
    "/simulacoes/{simulacao_id}/jogadores/{jogador_id}/dispensa",
    response_model=Dispensa,
    tags=["elenco"],
)
def dispensar(simulacao_id: int, jogador_id: int):
    """Rescinde com um jogador do seu elenco: paga metade dos salários que
    o contrato ainda deve e ele fica sem clube. Vale a qualquer rodada."""
    try:
        feita = mercado_service.dispensar(simulacao_id, jogador_id)
    except (TemporadaConcluida, PartidaEmAndamento, TransferenciaInvalida) as e:
        raise _erro_de_mercado(e) from e
    if feita is None:
        raise HTTPException(status_code=404, detail="Simulação ou jogador não encontrado")
    return feita


@router.get(
    "/simulacoes/{simulacao_id}/jogadores/{jogador_id}/contrato",
    response_model=ContratoJogador,
    tags=["contratos"],
)
def obter_contrato(simulacao_id: int, jogador_id: int):
    """Contrato atual de um jogador do seu elenco e as opções de renovação."""
    try:
        dados = contrato_service.ver_contrato(simulacao_id, jogador_id)
    except (TemporadaConcluida, PartidaEmAndamento, ContratoInvalido) as e:
        raise _erro_de_mercado(e) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação ou jogador não encontrado")
    return dados


@router.post(
    "/simulacoes/{simulacao_id}/renovacoes",
    response_model=RespostaRenovacao,
    tags=["contratos"],
)
def fazer_renovacao(simulacao_id: int, proposta: NovaRenovacao):
    """Proposta de renovação: o jogador aceita, contrapropõe ou recusa."""
    try:
        resposta = contrato_service.renovar(
            simulacao_id, proposta.jogador_id, proposta.salario,
            proposta.anos, proposta.multa, proposta.papel,
        )
    except (TemporadaConcluida, PartidaEmAndamento, ContratoInvalido) as e:
        raise _erro_de_mercado(e) from e
    if resposta is None:
        raise HTTPException(status_code=404, detail="Simulação ou jogador não encontrado")
    return resposta


@router.get(
    "/simulacoes/{simulacao_id}/marketing",
    response_model=Marketing,
    tags=["torcida"],
)
def ver_marketing(simulacao_id: int):
    """Torcida do clube dirigido e as campanhas de marketing possíveis."""
    try:
        dados = marketing_service.ver(simulacao_id)
    except TemporadaConcluida as e:
        raise _erro_de_mercado(e) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


@router.post(
    "/simulacoes/{simulacao_id}/marketing",
    response_model=Marketing,
    tags=["torcida"],
)
def fazer_campanha(simulacao_id: int, campanha: NovaCampanha):
    """Faz uma campanha de marketing (uma por turno, com caixa para pagar)."""
    try:
        dados = marketing_service.lancar(simulacao_id, campanha.tipo)
    except (TemporadaConcluida, PartidaEmAndamento, CampanhaInvalida) as e:
        raise _erro_de_mercado(e) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


@router.get(
    "/simulacoes/{simulacao_id}/copa",
    response_model=Copa,
    tags=["copa"],
)
def ver_copa(simulacao_id: int):
    """Copa entre as ligas (v1.6): as fases com os jogos, o campeão, a
    próxima data e onde o clube do técnico está. `copa` vem null quando o
    save não tem copa (só uma liga)."""
    dados = copa_service.ver(simulacao_id)
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


@router.get(
    "/simulacoes/{simulacao_id}/estadio",
    response_model=Estadio,
    tags=["estadio"],
)
def ver_estadio(simulacao_id: int):
    """Estádio do clube dirigido: capacidade, faixas do ingresso (com
    público e receita estimados) e o público da temporada."""
    try:
        dados = estadio_service.ver(simulacao_id)
    except TemporadaConcluida as e:
        raise _erro_de_mercado(e) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


@router.get(
    "/simulacoes/{simulacao_id}/olheiro",
    response_model=Olheiro,
    tags=["mercado"],
)
def ver_olheiro(simulacao_id: int):
    """O olheiro profissional do clube dirigido (v2.0): o nível e quanto
    custa trocar por cada um."""
    try:
        dados = olheiro_service.ver(simulacao_id)
    except TemporadaConcluida as e:
        raise _erro_de_mercado(e) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


@router.post(
    "/simulacoes/{simulacao_id}/relatorios",
    response_model=RelatorioPedido,
    status_code=201,
    tags=["mercado"],
)
def pedir_relatorio(simulacao_id: int, pedido: NovoRelatorio):
    """Pede ao olheiro o relatório de contratação de um observado (v2.0):
    fica pronto em alguns dias, pelo nível dele."""
    try:
        dados = relatorio_service.pedir(simulacao_id, pedido.nome)
    except (TemporadaConcluida, PartidaEmAndamento, PedidoInvalido) as e:
        raise _erro_de_mercado(e) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


@router.post(
    "/simulacoes/{simulacao_id}/olheiro",
    response_model=Olheiro,
    tags=["mercado"],
)
def trocar_olheiro(simulacao_id: int, novo: NovoNivelOlheiro):
    """Troca o olheiro pelo de outro nível (1 a 5): subir paga na hora a
    diferença até o fim da temporada; descer é de graça."""
    try:
        dados = olheiro_service.trocar(simulacao_id, novo.nivel)
    except (TemporadaConcluida, PartidaEmAndamento, TrocaInvalida) as e:
        raise _erro_de_mercado(e) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


# --- categorias de base do técnico (v2.0) ---

def _resposta_base(acao, nao_achou="Simulação não encontrada"):
    try:
        dados = acao()
    except (TemporadaConcluida, PartidaEmAndamento, AcaoInvalida) as e:
        raise _erro_de_mercado(e) from e
    if dados is None:
        raise HTTPException(status_code=404, detail=nao_achou)
    return dados


@router.get("/simulacoes/{simulacao_id}/base", response_model=Base, tags=["base"])
def ver_base(simulacao_id: int):
    """A base do clube dirigido: os jovens, o nível e a peneira."""
    return _resposta_base(lambda: base_service.ver(simulacao_id))


@router.post("/simulacoes/{simulacao_id}/base/nivel", response_model=Base, tags=["base"])
def trocar_nivel_base(simulacao_id: int, novo: NovoNivelBase):
    """Troca o nível da base (1 a 5): subir paga na hora a diferença até o
    fim da temporada; descer é de graça."""
    return _resposta_base(lambda: base_service.trocar_nivel(simulacao_id, novo.nivel))


@router.post(
    "/simulacoes/{simulacao_id}/base/peneira", response_model=PeneiraFeita, tags=["base"]
)
def fazer_peneira(simulacao_id: int):
    """Faz uma peneira: chegam jovens pelo nível da base. A próxima só
    depois de 90 dias no calendário."""
    return _resposta_base(lambda: base_service.fazer_peneira(simulacao_id))


@router.post(
    "/simulacoes/{simulacao_id}/base/olheiros", response_model=Base, tags=["base"]
)
def enviar_olheiro_base(simulacao_id: int, nova: NovaMissao):
    """Manda um olheiro da base para uma região por 1, 3 ou 6 meses, pagando
    a missão na hora. Ele manda um relatório com jovens a cada 30 dias."""
    return _resposta_base(
        lambda: olheiro_base_service.enviar(simulacao_id, nova.regiao, nova.meses)
    )


@router.post(
    "/simulacoes/{simulacao_id}/base/indicados/{indicado_id}",
    response_model=IndicadoTrazido,
    tags=["base"],
)
def trazer_indicado(simulacao_id: int, indicado_id: int):
    """Traz para a base um jovem indicado por um olheiro (precisa de vaga)."""
    return _resposta_base(
        lambda: olheiro_base_service.trazer(simulacao_id, indicado_id),
        "Indicado não encontrado",
    )


@router.delete(
    "/simulacoes/{simulacao_id}/base/indicados/{indicado_id}",
    response_model=Base,
    tags=["base"],
)
def descartar_indicado(simulacao_id: int, indicado_id: int):
    """Tira o jovem da lista de indicados."""
    return _resposta_base(
        lambda: olheiro_base_service.descartar(simulacao_id, indicado_id),
        "Indicado não encontrado",
    )


@router.post(
    "/simulacoes/{simulacao_id}/base/{jovem_id}/promover",
    response_model=Promovido,
    tags=["base"],
)
def promover_jovem(simulacao_id: int, jovem_id: int):
    """Sobe o jovem ao elenco, com o contrato padrão (3 temporadas)."""
    return _resposta_base(
        lambda: base_service.promover(simulacao_id, jovem_id), "Jovem não encontrado"
    )


@router.delete(
    "/simulacoes/{simulacao_id}/base/{jovem_id}", response_model=Base, tags=["base"]
)
def dispensar_jovem(simulacao_id: int, jovem_id: int):
    """Tira o jovem da base."""
    return _resposta_base(
        lambda: base_service.dispensar(simulacao_id, jovem_id), "Jovem não encontrado"
    )


@router.post(
    "/simulacoes/{simulacao_id}/estadio/ingresso",
    response_model=Estadio,
    tags=["estadio"],
)
def trocar_ingresso(simulacao_id: int, ingresso: NovoIngresso):
    """Troca a faixa do ingresso (popular, normal ou premium); vale a
    partir do próximo jogo em casa."""
    try:
        dados = estadio_service.definir_ingresso(simulacao_id, ingresso.faixa)
    except (TemporadaConcluida, PartidaEmAndamento, IngressoInvalido) as e:
        raise _erro_de_mercado(e) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


@router.post(
    "/simulacoes/{simulacao_id}/estadio/obra",
    response_model=Estadio,
    tags=["estadio"],
)
def ampliar_estadio(simulacao_id: int, obra: NovaObra):
    """Começa uma ampliação (pequena, média ou grande), paga à vista; uma
    por vez. Fica pronta depois do prazo, em rodadas jogadas."""
    try:
        dados = estadio_service.iniciar_obra(simulacao_id, obra.tipo)
    except (TemporadaConcluida, PartidaEmAndamento, ObraInvalida) as e:
        raise _erro_de_mercado(e) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


@router.post(
    "/simulacoes/{simulacao_id}/proxima-temporada",
    response_model=TemporadaCriada,
    status_code=201,
    tags=["carreira"],
)
def continuar_carreira(
    simulacao_id: int, usuario: int | None = Depends(id_do_usuario)
):
    """Modo carreira: cria a temporada seguinte de uma temporada concluída
    (com clube dirigido). Elencos, contratos e caixa são herdados; o resto
    começa do zero. Na primeira vez, a carreira é criada e esta temporada
    vira a temporada 1."""
    try:
        criada = carreira_service.proxima_temporada(simulacao_id)
    except CarreiraInvalida as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if criada is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    conta_service.definir_dono(criada["simulacao_id"], usuario)
    return criada


@router.get(
    "/carreiras/{carreira_id}",
    response_model=CarreiraDetalhe,
    tags=["carreira"],
)
def obter_carreira(carreira_id: int):
    """A carreira e suas temporadas, com o campeão de cada."""
    carreira = carreira_service.detalhe_carreira(carreira_id)
    if carreira is None:
        raise HTTPException(status_code=404, detail="Carreira não encontrada")
    return carreira


@router.get(
    "/simulacoes/{simulacao_id}",
    response_model=SimulacaoResponse,
    tags=["simulacoes"],
)
def obter_simulacao(
    simulacao_id: int,
    liga: str | None = Query(None, description="taldo ou premier; sem dizer, a do técnico"),
):
    """Classificação, rankings e recordes de uma liga de uma simulação
    salva (v1.6: por padrão, a liga do técnico)."""
    visao = simulacao_service.carregar_temporada(simulacao_id, liga)
    if visao is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return visao


@router.delete("/simulacoes/{simulacao_id}", status_code=204, tags=["simulacoes"])
def apagar_simulacao(simulacao_id: int):
    if not simulacao_service.apagar_simulacao(simulacao_id):
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return Response(status_code=204)


@router.get(
    "/simulacoes/{simulacao_id}/clubes/{clube_id}",
    response_model=ClubeDetalhe,
    tags=["simulacoes"],
)
def obter_clube(simulacao_id: int, clube_id: int):
    """Elenco e tabela de jogos de um clube dentro de uma simulação."""
    detalhe = simulacao_service.detalhe_clube(simulacao_id, clube_id)
    if detalhe is None:
        raise HTTPException(status_code=404, detail="Clube não encontrado")
    return detalhe


@router.get(
    "/simulacoes/{simulacao_id}/partidas/{partida_id}",
    response_model=PartidaDetalhe,
    tags=["simulacoes"],
)
def obter_partida(simulacao_id: int, partida_id: int):
    """Placar, estatísticas, timeline e escalações de uma partida."""
    detalhe = simulacao_service.detalhe_partida(simulacao_id, partida_id)
    if detalhe is None:
        raise HTTPException(status_code=404, detail="Partida não encontrada")
    return detalhe


@router.get(
    "/simulacoes/{simulacao_id}/jogadores/{jogador_id}",
    response_model=JogadorDetalhe,
    tags=["simulacoes"],
)
def obter_jogador(simulacao_id: int, jogador_id: int):
    """Ficha do jogador e o game log (nota partida a partida)."""
    detalhe = simulacao_service.game_log_jogador(simulacao_id, jogador_id)
    if detalhe is None:
        raise HTTPException(status_code=404, detail="Jogador não encontrado")
    return detalhe


# ---------------------------------------------------------------------------
# simulação interativa (v1.2): a partida do técnico transmitida
# ---------------------------------------------------------------------------

def _erro_transmissao(e):
    if isinstance(e, TransmissaoInvalida):
        return HTTPException(status_code=400, detail=str(e))
    return HTTPException(status_code=409, detail=str(e))


@router.post(
    "/simulacoes/{simulacao_id}/transmissao",
    response_model=Transmissao,
    tags=["simulacoes"],
)
def iniciar_transmissao(simulacao_id: int, decisao: RodadaDecisao | None = None):
    """Rola a bola na partida do técnico: grava a escalação (como o PATCH
    /decisao) e devolve a partida inteira. Nada da rodada é gravado até o
    `POST /rodadas`, que aplica as mudanças feitas durante o jogo. Se a
    partida já começou, retoma (e o corpo é ignorado)."""
    decisao = decisao or RodadaDecisao()
    try:
        dados = transmissao_service.iniciar(
            simulacao_id, decisao.tatica, decisao.formacao, decisao.xi,
            _posicionamento(decisao.posicionamento),
        )
    except (TemporadaConcluida, TransmissaoInvalida) as e:
        raise _erro_transmissao(e) from e
    except ValueError as e:
        raise _erro_de_valor(e) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


@router.get(
    "/simulacoes/{simulacao_id}/transmissao",
    response_model=Transmissao,
    tags=["simulacoes"],
)
def obter_transmissao(simulacao_id: int):
    """A partida em andamento (404 se não há)."""
    try:
        dados = transmissao_service.atual(simulacao_id)
    except TemporadaConcluida as e:
        raise _erro_transmissao(e) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Nenhuma partida em andamento")
    return dados


@router.get(
    "/simulacoes/{simulacao_id}/transmissao/estado",
    response_model=MomentoPartida,
    tags=["simulacoes"],
)
def obter_momento(simulacao_id: int, minuto: int = Query(..., ge=0)):
    """Os dois times ao fim do minuto: em campo, banco, substituições e
    tática — o que o técnico vê ao pausar."""
    try:
        dados = transmissao_service.estado(simulacao_id, minuto)
    except (TemporadaConcluida, TransmissaoInvalida) as e:
        raise _erro_transmissao(e) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


@router.post(
    "/simulacoes/{simulacao_id}/transmissao/decisoes",
    response_model=Transmissao,
    tags=["simulacoes"],
)
def decidir_na_partida(simulacao_id: int, decisao: DecisaoNova):
    """Muda a tática, a formação ou faz uma substituição a partir de
    `minuto` e devolve a partida refeita (igual até o minuto anterior)."""
    try:
        dados = transmissao_service.decidir(
            simulacao_id, decisao.minuto,
            tatica=decisao.tatica, sai=decisao.sai, entra=decisao.entra,
            formacao=decisao.formacao, posicoes=decisao.posicoes,
        )
    except (TemporadaConcluida, TransmissaoInvalida) as e:
        raise _erro_transmissao(e) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


@router.put(
    "/simulacoes/{simulacao_id}/transmissao/pausa",
    response_model=Transmissao,
    tags=["simulacoes"],
)
def confirmar_pausa(simulacao_id: int, pausa: PausaNova):
    """Confirma as mudanças da pausa (v1.7): tática, formação,
    substituições e trocas de posição, na ordem, valendo a partir de
    `minuto`. Trocam as já marcadas para ele; vazia desfaz todas."""
    try:
        dados = transmissao_service.pausa(
            simulacao_id, pausa.minuto,
            [m.model_dump(exclude_none=True) for m in pausa.mudancas],
        )
    except (TemporadaConcluida, TransmissaoInvalida) as e:
        raise _erro_transmissao(e) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação não encontrada")
    return dados


# ---------------------------------------------------------------------------
# planos de jogo (v1.2): escalações com nome; o padrão vem a cada rodada
# ---------------------------------------------------------------------------

def _posicionamento(p):
    """Posicionamento do corpo (Pydantic) → dict para os serviços."""
    return p.model_dump() if p is not None else None


def _resposta_planos(chamada):
    try:
        dados = chamada()
    except (TemporadaConcluida, PartidaEmAndamento) as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except (PlanoInvalido, ValueError) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if dados is None:
        raise HTTPException(status_code=404, detail="Simulação ou plano não encontrado")
    return dados


@router.get("/simulacoes/{simulacao_id}/planos", response_model=Planos, tags=["planos"])
def listar_planos(simulacao_id: int):
    """Os planos de jogo, qual está carregado para a próxima partida e se a
    escalação foi mexida depois de carregar. Save sem plano ganha o
    "Titular", com a escalação atual."""
    return _resposta_planos(lambda: plano_service.listar(simulacao_id))


@router.post("/simulacoes/{simulacao_id}/planos", response_model=Planos,
             status_code=201, tags=["planos"])
def criar_plano(simulacao_id: int, plano: NovoPlano):
    """Plano novo (o que não vier sai da escalação atual). Ele passa a ser
    o carregado."""
    return _resposta_planos(lambda: plano_service.criar(
        simulacao_id, plano.nome, plano.formacao, plano.tatica, plano.xi, plano.padrao,
        _posicionamento(plano.posicionamento),
    ))


@router.patch("/simulacoes/{simulacao_id}/planos/{plano_id}", response_model=Planos,
              tags=["planos"])
def editar_plano(simulacao_id: int, plano_id: int, plano: PlanoEdicao):
    """Renomeia, muda o molde ou marca como padrão. Não mexe na escalação
    da próxima partida."""
    return _resposta_planos(lambda: plano_service.atualizar(
        simulacao_id, plano_id, plano.nome, plano.formacao, plano.tatica,
        plano.xi, plano.padrao, _posicionamento(plano.posicionamento),
    ))


@router.delete("/simulacoes/{simulacao_id}/planos/{plano_id}", response_model=Planos,
               tags=["planos"])
def apagar_plano(simulacao_id: int, plano_id: int):
    """Apaga um plano (não o último); se era o padrão, outro assume."""
    return _resposta_planos(lambda: plano_service.apagar(simulacao_id, plano_id))


@router.post("/simulacoes/{simulacao_id}/planos/{plano_id}/usar", response_model=Planos,
             tags=["planos"])
def usar_plano(simulacao_id: int, plano_id: int):
    """Carrega o plano na escalação da próxima partida (409 com a partida
    já rolando)."""
    return _resposta_planos(lambda: plano_service.usar(simulacao_id, plano_id))


# ---------------------------------------------------------------------------
# caixa de entrada (v1.3): mensagens dos setores do clube
# ---------------------------------------------------------------------------

def _caixa_ou_404(caixa, oque="Simulação não encontrada"):
    if caixa is None:
        raise HTTPException(status_code=404, detail=oque)
    return caixa


@router.get("/simulacoes/{simulacao_id}/mensagens", response_model=CaixaDeEntrada,
            tags=["caixa"])
def listar_mensagens(simulacao_id: int):
    """As mensagens do diretor de futebol, do departamento médico, do
    auxiliar técnico e da diretoria, da mais nova para a mais antiga."""
    return _caixa_ou_404(mensagem_service.listar(simulacao_id))


@router.post("/simulacoes/{simulacao_id}/mensagens/{mensagem_id}/lida",
             response_model=CaixaDeEntrada, tags=["caixa"])
def ler_mensagem(simulacao_id: int, mensagem_id: int):
    """Marca uma mensagem como lida."""
    return _caixa_ou_404(
        mensagem_service.ler(simulacao_id, mensagem_id), "Mensagem não encontrada"
    )


@router.post("/simulacoes/{simulacao_id}/mensagens/lidas",
             response_model=CaixaDeEntrada, tags=["caixa"])
def ler_todas_as_mensagens(simulacao_id: int):
    """Marca todas como lidas."""
    return _caixa_ou_404(mensagem_service.ler_todas(simulacao_id))
