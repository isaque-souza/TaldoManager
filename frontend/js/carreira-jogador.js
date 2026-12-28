// Criação do atleta e painel pessoal do Modo Carreira de Jogador.

import { $, estado, esconderTudo, limparAviso, pedir } from "./nucleo.js";
import { escudo } from "./identidade.js";
import { escapar, ganhoDoTreino, htmlRotina, ligarRotina } from "./rotina-jogador.js";
import { htmlOportunidades, ligarOportunidades } from "./oportunidades-jogador.js";

const FUNCOES = [
  "Goleiro", "Zagueiro", "Lateral", "Volante", "Meia central",
  "Meia-atacante", "Ponta", "Segundo atacante", "Centroavante",
];
const LINHA = ["velocidade", "finalizacao", "passe", "drible", "marcacao", "fisico"];
const GOLEIRO = ["reflexos", "posicionamento"];
const NOMES = {
  velocidade: "Velocidade", finalizacao: "Finalização", passe: "Passe",
  drible: "Drible", marcacao: "Marcação", fisico: "Físico",
  reflexos: "Reflexos", posicionamento: "Posicionamento",
};
// o peso de cada atributo no nível (domain/desenvolvimento_jogador.py), na
// ordem de LINHA
const PESOS = {
  "Zagueiro": [0.15, 0.05, 0.12, 0.08, 0.35, 0.25],
  "Lateral": [0.25, 0.05, 0.18, 0.12, 0.25, 0.15],
  "Volante": [0.10, 0.05, 0.24, 0.09, 0.30, 0.22],
  "Meia central": [0.12, 0.10, 0.30, 0.20, 0.13, 0.15],
  "Meia-atacante": [0.14, 0.18, 0.27, 0.27, 0.06, 0.08],
  "Ponta": [0.28, 0.16, 0.16, 0.28, 0.04, 0.08],
  "Segundo atacante": [0.18, 0.28, 0.16, 0.24, 0.04, 0.10],
  "Centroavante": [0.18, 0.36, 0.08, 0.14, 0.04, 0.20],
  "Goleiro": [0.55, 0.45],
};
// um atleta de nível 66 em cada posição
const INICIAIS = {
  "Zagueiro": [62, 50, 60, 57, 72, 70],
  "Lateral": [70, 52, 65, 63, 68, 65],
  "Volante": [62, 54, 66, 61, 69, 68],
  "Meia central": [64, 61, 70, 67, 62, 65],
  "Meia-atacante": [66, 65, 69, 69, 48, 59],
  "Ponta": [70, 64, 64, 69, 47, 59],
  "Segundo atacante": [67, 69, 64, 67, 45, 62],
  "Centroavante": [66, 70, 58, 62, 42, 69],
  "Goleiro": [66, 66],
};
const CHANCES = {
  titular: "titular provável", disputa: "briga por vaga",
  rotacao: "deve entrar no decorrer", dificil: "difícil jogar agora",
};
let clubes = [];
let clubeEscolhido = false;   // o usuário mexeu: a sugestão não troca mais
let pedidoDeClubes = 0;
let nivelDosClubes = "";

export function prepararCriacaoCarreira(lista) {
  clubes = lista || [];
  clubeEscolhido = false;
  nivelDosClubes = "";
  $("cj-funcao").innerHTML = FUNCOES.map((f) =>
    `<option${f === "Meia central" ? " selected" : ""}>${f}</option>`).join("");
  listarClubes();
  $("cj-funcao").onchange = renderAtributos;
  $("cj-potencial").oninput = atualizarOverall;
  $("cj-clube").onchange = () => { clubeEscolhido = true; mostrarChance(); };
  $("cj-usar-sugerido").onclick = () => {
    $("cj-clube").value = $("cj-usar-sugerido").dataset.clube;
    clubeEscolhido = false;
    mostrarChance();
  };
  $("carreira-jogador-form").onsubmit = criarCarreira;
  renderAtributos();
}

function listarClubes(chances = {}) {
  const atual = $("cj-clube").value;
  $("cj-clube").innerHTML = [...clubes]
    .sort((a, b) => a.pais.localeCompare(b.pais) || b.forca - a.forca)
    .map((c) => `<option value="${escapar(c.nome)}" data-chance="${chances[c.nome] || ""}">${escapar(c.nome)} · ${escapar(c.pais)} · força ${Math.round(c.forca)}${chances[c.nome] ? ` · ${CHANCES[chances[c.nome]]}` : ""}</option>`)
    .join("");
  if (atual) $("cj-clube").value = atual;
}

function mostrarChance() {
  const chance = $("cj-clube").selectedOptions[0]?.dataset.chance;
  const sugerido = $("cj-usar-sugerido").dataset.clube;
  $("cj-chance").textContent = chance ? `Estimativa neste clube: ${CHANCES[chance]}.` : "";
  $("cj-usar-sugerido").hidden = !sugerido || $("cj-clube").value === sugerido;
  $("cj-usar-sugerido").textContent = `Usar o sugerido: ${sugerido || ""}`;
}

async function estimarClubes(nivel) {
  const chave = `${$("cj-funcao").value}|${nivel}`;
  if (chave === nivelDosClubes) return;
  nivelDosClubes = chave;
  const pedido = ++pedidoDeClubes;
  await new Promise((pronto) => setTimeout(pronto, 250));   // espera soltar o controle
  if (pedido !== pedidoDeClubes) return;
  const dados = await pedir(`/carreiras-jogador/oportunidades?${new URLSearchParams({ funcao: $("cj-funcao").value, nivel })}`);
  if (!dados || pedido !== pedidoDeClubes) return;
  listarClubes(Object.fromEntries(dados.clubes.map((c) => [c.clube, c.chance])));
  $("cj-usar-sugerido").dataset.clube = dados.sugerido;
  if (!clubeEscolhido) $("cj-clube").value = dados.sugerido;
  mostrarChance();
}

export function selecionarModoNovo(modo) {
  const jogador = modo === "jogador";
  $("criacao-manager").hidden = jogador;
  $("criacao-jogador").hidden = !jogador;
  document.querySelectorAll("[data-novo-modo]").forEach((b) =>
    b.classList.toggle("ativa", b.dataset.novoModo === modo)
  );
}

function renderAtributos() {
  const keys = $("cj-funcao").value === "Goleiro" ? GOLEIRO : LINHA;
  $("cj-secundaria").innerHTML = `<option value="">Nenhuma</option>` +
    FUNCOES.filter((f) => f !== $("cj-funcao").value)
      .map((f) => `<option>${f}</option>`).join("");
  const defaults = INICIAIS[$("cj-funcao").value];
  $("cj-atributos").innerHTML = keys.map((key, i) => `
    <label class="atributo-criacao"><span>${NOMES[key]}</span>
      <input type="range" min="40" max="80" value="${defaults[i]}" data-atributo="${key}" />
      <output id="valor-${key}">${defaults[i]}</output>
    </label>`).join("");
  $("cj-atributos").querySelectorAll("input").forEach((input) => {
    input.oninput = atualizarOverall;
  });
  atualizarOverall();
}

function atributosForm() {
  return Object.fromEntries([...$("cj-atributos").querySelectorAll("[data-atributo]")]
    .map((input) => [input.dataset.atributo, Number(input.value)]));
}

function atualizarOverall() {
  const stats = atributosForm();
  const pesos = PESOS[$("cj-funcao").value];
  const overall = Math.floor(Object.values(stats).reduce((a, b, i) => a + b * pesos[i], 0) + 0.5 + 1e-9);
  estimarClubes(overall);
  $("cj-overall").textContent = `GER ${overall}`;
  $("cj-atributos").querySelectorAll("[data-atributo]").forEach((input) => {
    const value = Number(input.value);
    $(`valor-${input.dataset.atributo}`).textContent = value;
  });
  const teto = $("cj-potencial");
  if (teto.value && Number(teto.value) < Math.max(...Object.values(stats))) {
    teto.setCustomValidity("O potencial precisa alcançar todos os atributos iniciais.");
  } else teto.setCustomValidity("");
}

async function criarCarreira(event) {
  event.preventDefault();
  limparAviso();
  const form = event.currentTarget;
  atualizarOverall();
  if (!form.reportValidity()) return;
  $("cj-criar").disabled = true;
  $("cj-recusa").textContent = "";
  const payload = {
    nome: $("cj-nome").value.trim(),
    idade: Number($("cj-idade").value),
    nacionalidade: $("cj-nacionalidade").value.trim().toUpperCase(),
    pe_dominante: $("cj-pe").value,
    funcao: $("cj-funcao").value,
    secundarias: $("cj-secundaria").value ? [$("cj-secundaria").value] : [],
    atributos: atributosForm(),
    potencial: Number($("cj-potencial").value),
    clube: $("cj-clube").value,
  };
  const criada = await pedir("/carreiras-jogador", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  }, (motivo) => {
    $("cj-recusa").textContent = motivo.startsWith("Esse nome já existe")
      ? `Já existe um jogador chamado ${payload.nome} no jogo. Use outro nome, como um apelido ou mais um sobrenome.`
      : `${motivo}.`;
  });
  $("cj-criar").disabled = false;
  if (criada) await mostrarCarreiraJogador(criada.id);
}

export async function mostrarCarreiraJogador(simId) {
  limparAviso();
  const dados = await pedir(`/simulacoes/${simId}/carreira-jogador`);
  if (!dados) return;
  estado.simId = Number(simId);
  estado.carreiraJogador = dados;
  esconderTudo();
  $("carreira-jogador").hidden = false;
  renderPainel(dados);
}

function renderPainel(dados) {
  const simId = dados.simulacao_id;
  const j = dados.jogador;
  const foco = Object.keys(j.atributos).map((k) => `<option value="${escapar(k)}">${NOMES[k]}</option>`).join("");
  const proximo = dados.proxima_partida;
  const status = dados.carreira_estado === "aposentado"
    ? "Carreira encerrada · aposentado"
    : dados.estado === "concluida" ? "Temporada encerrada" : `Temporada ${dados.temporada} · ${dados.data}`;
  $("cj-dashboard").innerHTML = `
    <header class="carreira-hero">
      <div class="carreira-avatar" aria-hidden="true">${escapar(j.nome.split(/\s+/).slice(0, 2).map((p) => p[0]).join(""))}</div>
      <div class="carreira-hero-copy">
        <span class="carreira-kicker">${status}</span>
        <h1>${escapar(j.nome)}</h1>
        <p>${escapar(j.funcao)} · ${j.idade} anos · ${escapar(j.nacionalidade)} · pé ${escapar(j.pe_dominante)}</p>
      </div>
      <div class="carreira-clube">${j.livre ? `<strong>Sem clube</strong><small>Último: ${escapar(j.clube)}</small>` : `${escudo(j.clube, 42)}<strong>${escapar(j.clube)}</strong><small>Camisa ${j.numero ?? "—"}</small>`}</div>
    </header>
    <div class="carreira-tiles">
      <article><small>Overall</small><strong>${j.overall}</strong><span>Potencial ${j.potencial}</span></article>
      <article><small>Partidas</small><strong>${j.partidas}</strong><span>Nota média ${Number(j.nota_media).toFixed(1)}</span></article>
      <article><small>Gols e assistências</small><strong>${j.gols} · ${j.assistencias}</strong><span>Contribuições em campo</span></article>
      <article><small>Energia</small><strong>${j.energia}%</strong><span>${j.lesionado ? `Lesão: ${j.rodadas_lesao} jogos fora` : "Disponível"}</span></article>
    </div>
    ${htmlOportunidades(dados)}
    ${htmlRotina(dados, NOMES)}
    <div class="carreira-colunas">
      <article class="carreira-painel">
        <header><div><span class="carreira-kicker">Preparação</span><h2>Treino individual</h2></div><span class="carreira-energia">${j.energia}% energia</span></header>
        <p>Cada sessão aproxima o atributo do próximo ponto: rende mais descansado, jovem e longe do potencial. Jogar e treinar com o clube também faz crescer. O nível geral acompanha os atributos.</p>
        <div class="carreira-treino-controles">
          <label>Foco<select id="cj-foco">${foco}</select></label>
          <button id="cj-treinar" ${dados.treino_disponivel ? "" : "disabled"}>Treinar</button>
        </div>
        <small class="salvo">${dados.treino_disponivel ? "Sessão disponível nesta semana." : `Próxima sessão: ${dados.proximo_treino_em}${j.lesionado ? " · recuperação necessária" : ""}`}</small>
        <div class="carreira-atributos-lista">${Object.entries(j.atributos).map(([key, value]) => `
          <div title="${j.progresso[key]}% do caminho até ${value + 1}"><span>${NOMES[key]}</span><b>${value}${j.progresso[key] ? `<small class="salvo"> +${j.progresso[key]}%</small>` : ""}</b><i><em style="width:${value}%"></em></i></div>`).join("")}</div>
        <h3 class="secao">Últimos treinos</h3>
        ${dados.historico_treinos.length ? `<ul class="carreira-eventos">${dados.historico_treinos.slice(0, 4).map((t) => `<li><span>${escapar(t.data)} · ${NOMES[t.foco] || escapar(t.foco)}</span><strong>${ganhoDoTreino(t.atributo_antes, t.atributo_depois, t.ganho)}</strong></li>`).join("")}</ul>` : `<p class="vazio">Sua primeira sessão ainda está à espera.</p>`}
      </article>
      <article class="carreira-painel carreira-partida">
        <span class="carreira-kicker">Agenda do atleta</span><h2>Próximo compromisso</h2>
        ${proximo && !proximo.adversario ? `<p>Você está sem clube. A próxima rodada é em ${escapar(proximo.data_fmt)}.</p>
          <button id="cj-continuar" class="secondary">Avançar até o dia da rodada</button>
          <button id="cj-jogar">Passar a rodada</button>` : proximo ? `<div class="carreira-confronto"><span>${escudo(j.clube, 36)}${escapar(j.clube)}</span><b>${proximo.mando === "casa" ? "VS" : "@"}</b><span>${escapar(proximo.adversario)}</span></div><p>${escapar(proximo.data_fmt)} · ${escapar(proximo.competicao)}${proximo.competicao === "Liga" ? ` · rodada ${proximo.rodada}` : ""} · ${proximo.mando === "casa" ? "Em casa" : "Fora"}</p>
          <button id="cj-continuar" class="secondary">Avançar até o dia do jogo</button>
          <button id="cj-jogar">Simular partida</button>` : `<p class="vazio">${dados.carreira_estado === "aposentado" ? "O histórico da carreira continua disponível abaixo." : "A temporada chegou ao fim."}</p>`}
        <div class="carreira-contrato"><span>Contrato</span><strong>${j.livre ? "Sem contrato" : `${j.contrato_anos} temporada${j.contrato_anos === 1 ? "" : "s"} restante${j.contrato_anos === 1 ? "" : "s"}`}</strong><small>${j.livre ? "Referência de salário anual" : "Salário anual"} ${new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL", maximumFractionDigits: 0 }).format(j.salario)}</small></div>
        <h3 class="secao">Últimas atuações</h3>
        ${dados.partidas_recentes.length ? `<ul class="carreira-eventos">${dados.partidas_recentes.map((p) => `<li><span>${escapar(p.competicao || "Liga")} · rodada ${p.rodada} · ${escapar(p.posicao || j.funcao)} · ${p.minutos} min<br>${p.finalizacoes} finaliz. (${p.finalizacoes_gol} no gol) · ${p.passes_chave} passes-chave · ${p.desarmes} desarmes · ${p.interceptacoes} intercept.</span><strong>${p.gols} G · ${p.assistencias} A · ${Number(p.nota).toFixed(1)}${p.lesao_rodadas ? ` · lesão (${p.lesao_rodadas} j)` : ""}</strong></li>`).join("")}</ul>` : `<p class="vazio">As atuações aparecem aqui após as partidas simuladas.</p>`}
        <h3 class="secao">Histórico profissional</h3>
        <p class="salvo">${dados.totais_carreira.temporadas} temporadas · ${dados.totais_carreira.partidas} partidas · ${dados.totais_carreira.gols} gols · ${dados.totais_carreira.assistencias} assistências</p>
        <ul class="carreira-eventos">${dados.historico_temporadas.map((t) => `<li><span>Temporada ${t.temporada} · ${t.livre ? "sem clube" : escapar(t.clube)}${t.emprestado_ao ? ` (emprestado ao ${escapar(t.emprestado_ao)})` : ""} · GER ${t.overall}</span><strong>${t.partidas} J · ${t.gols} G · ${t.assistencias} A</strong></li>`).join("")}</ul>
        ${dados.pode_continuar ? `<button id="cj-proxima">Começar próxima temporada</button>` : ""}
      </article>
    </div>`;
  const aoMudar = (novos) => { estado.carreiraJogador = novos; renderPainel(novos); };
  ligarOportunidades(simId, aoMudar);
  ligarRotina(simId, dados, {
    aoMudar,
    avancarDia: () => avancar(simId, "dia"),
  });
  $("cj-treinar")?.addEventListener("click", () => treinar(simId));
  $("cj-continuar")?.addEventListener("click", () => avancar(simId, "continuar"));
  $("cj-jogar")?.addEventListener("click", () => jogarRodada(simId));
  $("cj-proxima")?.addEventListener("click", () => proximaTemporada(simId));
  $("cj-voltar").onclick = () => window.dispatchEvent(new CustomEvent("taldo:inicio"));
}

async function treinar(simId) {
  const foco = $("cj-foco").value;
  const dados = await pedir(`/simulacoes/${simId}/carreira-jogador/treino`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ foco }),
  });
  if (dados) {
    estado.carreiraJogador = dados;
    renderPainel(dados);
  }
}

async function avancar(simId, passo) {
  const dados = await pedir(`/simulacoes/${simId}/calendario/${passo}`, { method: "POST" });
  if (dados) await mostrarCarreiraJogador(simId);
}

async function jogarRodada(simId) {
  const dados = await pedir(`/simulacoes/${simId}/rodadas`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: "{}",
  });
  if (dados) await mostrarCarreiraJogador(simId);
}

async function proximaTemporada(simId) {
  const criada = await pedir(`/simulacoes/${simId}/carreira-jogador/proxima-temporada`, { method: "POST" });
  if (criada?.simulacao_id) await mostrarCarreiraJogador(criada.simulacao_id);
  else if (criada?.aposentado) await mostrarCarreiraJogador(simId);
}

window.addEventListener("taldo:abrir-carreira-jogador", (event) => {
  const id = event.detail?.id;
  if (id) mostrarCarreiraJogador(Number(id));
});
