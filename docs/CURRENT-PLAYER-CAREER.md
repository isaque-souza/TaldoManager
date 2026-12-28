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
- Treinos individuais melhoram o atributo real que o motor usa, consomem
  energia, respeitam lesões e têm intervalo de sete dias.

## Desenvolvimento

`domain/desenvolvimento_jogador.py`, sem sorteio. Vale só para o atleta; os outros
jogadores seguem `domain/evolucao.py`.

- Só os atributos evoluem, com decimais guardados em `jogador.atributos_bonus`; a
  ficha mostra o ponto completo e o caminho até o próximo (`progresso`). O nível é a
  média dos atributos com o peso da posição (`PESOS`, repetidos no formulário e
  conferidos por teste) e muda durante a temporada.
- `passar_rodada`, a cada rodada de liga: crescimento com o clube, conforme idade,
  distância do potencial, minutos, energia no apito e nível dos companheiros.
- `treinar`, a cada sessão individual ou academia: ganho no atributo trabalhado,
  menor com a idade, o cansaço e a proximidade do potencial.
- O potencial é uma referência: o ganho some perto dele, mas ele nunca reduz um
  atributo nem cai antes dos 30. Um atributo pode passar dele em até 6 pontos.
- Declínio a partir dos 30 (goleiro, 33), rodada a rodada, em ritmo próprio de cada
  um: velocidade e físico primeiro. Treinar e jogar seguram parte da queda.
- Na virada ele só faz aniversário (`virar_ano`); o resultado de `envelhecer` é
  descartado para ele, depois de consumir o mesmo RNG.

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
  entre -2 e +2. A academia melhora um pouco o físico (goleiro: reflexos).
- Treinos do clube (terça e quinta) só ocupam horário: o motor já conta o
  cansaço deles na recuperação entre partidas.
- A copa do clube do atleta usa `copa_pendente`, como no Manager: é jogada na
  quarta, e a rotina entre sábado e quarta conta.
- API: `POST /simulacoes/{id}/carreira-jogador/rotina` e
  `DELETE .../rotina/{atividade_id}`. Tela: `frontend/js/rotina-jogador.js`.

## Propostas e entrevistas

- `domain/propostas_jogador.py` decide quem procura o atleta e como o clube
  reage; preço, vaga, papel, interesse e salário vêm das regras do Manager
  (`mercado`, `ofertas`, `contrato`, `vontade`). Cada clube tem um peso de procura:
  encaixe no nível dos titulares, carência, fase, minutos, fama, idade, promessa,
  preço diante do caixa e distância de prestígio (a segunda divisão aparece menos).
  A soma dá a chance de surgir alguém; cada peso, quem. `domain/entrevistas_jogador.py`
  tem os temas e efeitos. O sorteio é próprio, sem tocar no RNG do save.
- `services/oportunidade_jogador_service.py` cria tudo na transação da rodada ou
  da virada e responde às escolhas. Tabelas `proposta_jogador` e
  `entrevista_jogador`; tela em `frontend/js/oportunidades-jogador.js`.
- Propostas chegam só com a janela aberta: na virada de temporada e antes da
  rodada 20. A de outro clube vale até a rodada seguinte; a renovação, até o fim da
  temporada. Ela é oferecida na rodada 20 a quem está no último ano ou, com 10 jogos,
  a quem já vale 1,5 vez o que ganha.
- Contrato que vence sem conversa é renovado por 3 temporadas (2 a partir dos 32): o
  salário anda 60% do caminho até o de mercado (queda de no máximo 20%) e a multa é
  refeita pelo valor atual. Negociar costuma render mais.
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

- **Pedir para sair** usa `Jogador.a_venda`: multiplica a procura por 4 em cada
  janela, sem garantir proposta, e o clube pede 10% menos, salvo pelo craque. Custa fama e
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

## Criação

`GET /carreiras-jogador/oportunidades?funcao=&nivel=` compara o nível com o pior
titular do setor em cada clube e devolve a chance estimada de jogar e um clube
sugerido. O formulário começa com um meia central 66/82.

## Métricas de equilíbrio

`python -m scripts.metricas_carreira servir|relatorio --db ...` observa um save sem
alterá-lo: abre o app normal e anota energia, atributos, dinheiro e minutos.

## Validação

Python 3.12 em `/private/tmp/taldo-career-venv` (temporário). A partir de
`backend/`: `python -m pytest -q -n 6 --dist worksteal`.

As migrações são aditivas. Um save do Manager criado com o código anterior foi
migrado e jogado por nove rodadas nos dois códigos: RNG, partidas, elencos,
caixa e mensagens iguais. A tela foi percorrida no Chrome. Não há testes
automáticos de JavaScript no projeto.

## Próximas prioridades

1. Jogar uma temporada manual e, com as métricas dela, calibrar energia por posição,
   dinheiro, bem-estar e custos da rotina (ainda não mexidos).
2. Relacionamentos, eventos contextuais e uso de `patrimonio_jogador`.
3. Reputação, convocações, premiações, recordes e legado de aposentadoria.
4. Usar as ações individuais já persistidas para avaliações e prêmios mais
   profundos, e expandir o tracking sem duplicar a simulação.
