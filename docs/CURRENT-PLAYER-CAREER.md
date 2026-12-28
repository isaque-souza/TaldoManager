# Carreira de Jogador — arquitetura atual

## Estado

O Modo Carreira de Jogador abre um save sazonal no mesmo universo do Modo
Manager. O usuário cria um atleta, escolhe o primeiro clube, assina um contrato
inicial, treina semanalmente, avança o calendário e acompanha atuações que o
motor de partidas simulou sozinho. A IA escolhe escalações, tática e mercado.

## Identidade e simulação

- `carreira_jogador` guarda a identidade persistente: nome, idade de origem,
  nacionalidade, pé dominante, posição, potencial e estado da carreira.
- `jogador` segue como entidade do universo para elenco, atributos, contratos,
  escalações, partidas e estatísticas. `jogador.carreira_jogador_id` liga os
  snapshots sazonais ao perfil.
- `simulacao.modo_jogo` distingue Manager e Jogador. A Carreira mantém o clube
  do atleta no campo `clube_usuario` para compatibilidade com calendário e
  classificação; o avanço de rodada passa `None` ao motor e deixa toda a
  gestão esportiva com a IA.
- O middleware bloqueia mutações administrativas nos saves de atleta. Rotina,
  resposta a propostas e entrevistas,
  avanço de calendário, simulação de rodada, continuação sazonal e exclusão do
  save continuam disponíveis.
- A tabela `atuacao` registra posição ocupada, titularidade, entrada/saída,
  finalizações, passes-chave, dribles, ações defensivas, cartões, lesões,
  gols, assistências e nota. O game log deriva minutos desses tempos.
- Atuações de copas vêm do resumo que o próprio motor grava no estado da
  competição e entram no mesmo histórico e nos totais da carreira, sem contar
  partidas eliminatórias na classificação da liga.
- Treinos individuais acrescentam um bônus ao atributo real que o motor usa,
  consomem energia, respeitam lesões e potencial e têm intervalo de sete dias.

## Rotina pessoal

- `domain/rotina_jogador.py`: regras puras (catálogo, efeitos, custos, limites,
  conflitos). Não sorteia nada.
- `services/rotina_jogador_service.py`: agenda, avanço dos dias e carteira.
- `repositories/vida_jogador_repository.py`: `agenda_jogador`,
  `carteira_jogador`, `movimento_financeiro_jogador`. A tabela
  `patrimonio_jogador` existe, mas ainda não é usada.
- Não há segundo calendário: tudo usa `simulacao.data_atual` e
  `domain/calendario.py`. `planejar` aplica a rotina em memória; `gravar`
  escreve na mesma transação em que a data muda, com uma trava que recusa o
  avanço se o save andou em outra aba.
- Um dia fecha quando o calendário sai dele. No dia do jogo, o que começa antes
  do apito vale antes da partida; o resto, ao sair do dia.
- Atividade sem saldo ou condição física é cancelada com motivo, sem cobrança.
- Entradas: luvas (um mês de salário) e salário anual / 12 no dia 1º, inclusive
  nas férias. Carreiras criadas antes da carteira começam com saldo zero.
- Bem-estar: volta 25% do caminho até 50 a cada segunda e muda o rendimento
  entre -2 e +2. Quatro academias dão +1 de físico (goleiro: reflexos).
- Treinos do clube (terça e quinta) só ocupam horário: o motor já conta o
  cansaço deles na recuperação entre partidas.
- A copa do clube do atleta usa `copa_pendente`, como no Manager: é jogada na
  quarta, e a rotina entre sábado e quarta conta.
- API: `POST /simulacoes/{id}/carreira-jogador/rotina` e
  `DELETE .../rotina/{atividade_id}`. Tela: `frontend/js/rotina-jogador.js`.

## Propostas e entrevistas

- `domain/propostas_jogador.py` decide quem procura o atleta e como o clube
  reage; preço, vaga, papel, interesse e salário vêm das regras do Manager
  (`mercado`, `ofertas`, `contrato`, `vontade`). `domain/entrevistas_jogador.py`
  tem os temas e efeitos. O sorteio é próprio, sem tocar no RNG do save.
- `services/oportunidade_jogador_service.py` cria tudo na transação da rodada ou
  da virada e responde às escolhas. Tabelas `proposta_jogador` e
  `entrevista_jogador`; tela em `frontend/js/oportunidades-jogador.js`.
- Propostas chegam só com a janela aberta: na virada de temporada e antes da
  rodada 20. A de outro clube vale até a rodada seguinte; a renovação, oferecida
  na rodada 20 a quem está no último ano, até o fim da temporada.
- O atleta pode pedir mais uma vez: o clube melhora, mantém ou desiste, conforme
  um teto que a tela não mostra.
- Aceitar usa `mercado.transferir` ou `contrato.renovar` e grava elenco, caixas,
  histórico, clube do save e luvas (um mês de salário) numa transação só. Com
  jogo da copa pendente, a transferência espera.
- Um jovem com potencial atrai clubes que apostam nele, mesmo abaixo dos
  titulares deles (`propostas_jogador.quer`).
- Entrevistas surgem após o jogo, com propostas na mesa ou na chegada a um
  clube. Cada resposta troca fama por bem-estar e vale até a próxima rodada.
- API: `POST .../carreira-jogador/propostas/{id}` (`aceitar`, `recusar`,
  `negociar`), `.../entrevista/{id}` e `.../pedidos`.

## Vínculo: saída, empréstimo e sem clube

- **Pedir para sair** usa `Jogador.a_venda`: garante a busca por interessados em
  cada janela e o clube pede 10% menos, salvo pelo craque. Custa fama e
  bem-estar. Com a janela aberta, a resposta vem na hora, uma leva por rodada.
- **Empréstimo** (`carreira_jogador.quer_emprestimo`) segue `domain/emprestimo.py`
  e a tabela `emprestimo`. Titular e ídolo não são emprestados; salário e
  contrato continuam os do clube de origem. Na volta, o save passa a seguir o
  clube de origem; se a copa pendente era só do outro clube, ela é jogada sem ele.
- **Sem clube:** no último ano, quem recusou renovar ou pediu para sair fica livre
  na virada. Os outros ainda renovam sozinhos. Se a saída deixaria o clube
  abaixo do elenco mínimo, o contrato é renovado mesmo assim.
- Livre, o atleta fica em `campeonato.livres` e `jogador.livre = 1`;
  `clube_usuario` guarda o último clube só como referência. Não recebe salário nem
  joga; treina, descansa e se recupera de lesão. A CPU não o contrata nem o
  descarta. Assina em qualquer época, recebe as luvas do Manager e, se ninguém
  precisar dele, clubes menores com vaga ainda fazem proposta.

## Validação

Python 3.12 em `/private/tmp/taldo-career-venv` (temporário). A partir de
`backend/`: `python -m pytest -q -n 6 --dist worksteal`.

As migrações são aditivas. Um save do Manager criado com o código anterior foi
migrado e jogado por nove rodadas nos dois códigos: RNG, partidas, elencos,
caixa e mensagens iguais. A tela foi percorrida no Chrome. Não há testes
automáticos de JavaScript no projeto.

## Próximas prioridades

1. Calibrar energia, dinheiro, bem-estar e frequência de propostas jogando.
2. Relacionamentos, eventos contextuais e uso de `patrimonio_jogador`.
3. Reputação, convocações, premiações, recordes e legado de aposentadoria.
4. Usar as ações individuais já persistidas para avaliações e prêmios mais
   profundos, e expandir o tracking sem duplicar a simulação.
