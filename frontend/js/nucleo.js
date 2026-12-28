// Núcleo: estado compartilhado, navegação (← Voltar) e rede.

import { mostrarTemporada } from "./temporada.js";
import { mostrarRodadaTela } from "./rodada.js";
import { abrirClube } from "./clube.js";
import { abrirPartida } from "./partida.js";
import { abrirJogador } from "./jogador.js";
import { mostrarCarreira } from "./carreira.js";
import { reabrirPosJogo } from "./posjogo.js";

export function $(id) { return document.getElementById(id); }
// a API serve o próprio frontend: caminhos relativos ao mesmo endereço
export function api() { return ""; }

// estado compartilhado entre as telas (um objeto: módulos não
// podem reatribuir variáveis importadas de outro módulo)
export const estado = {
  temporada: null,   // payload da simulação aberta
  simId: null,
  abaAtual: "classificacao",
  clubeAtualId: null,
  partidaAtualId: null,
  jogadorAtualId: null,
  rodadaInfo: null,   // payload de /rodadas/proxima
  rodadaResultado: null,   // payload de POST /rodadas
  faseRodada: "antes",   // "antes" | "depois"
  abaRodada: "hub",   // tela antes da rodada: "hub" (menu do clube) ou a seção aberta
  elencoClube: null,   // { elenco, formacoes } do clube escolhido
  carreira: null,   // payload de /carreiras/{id} (tela da carreira)
  carreiraJogador: null,
};
export const pilhaVoltar = [];   // thunks para o botão "← Voltar"

export const SECOES = ["conta", "inicio", "prejogo", "aovivo", "posjogo", "temporada", "rodada", "clube", "partida", "jogador", "carreira", "carreira-jogador"];

export function esconderTudo() {
  SECOES.forEach((id) => ($(id).hidden = true));
  $("menu").hidden = false;   // a tela inicial esconde de novo
}

export function secaoVisivel() {
  return SECOES.find((id) => !$(id).hidden);
}

// thunk que reabre exatamente a tela visível agora
export function thunkAtual() {
  switch (secaoVisivel()) {
    case "clube": return () => abrirClube(estado.clubeAtualId);
    case "partida": return () => abrirPartida(estado.partidaAtualId);
    case "jogador": return () => abrirJogador(estado.jogadorAtualId);
    case "rodada": return () => mostrarRodadaTela();
    case "carreira": return () => mostrarCarreira();
    case "carreira-jogador": return () => window.dispatchEvent(new CustomEvent("taldo:abrir-carreira-jogador", { detail: { id: estado.simId } }));
    case "posjogo": return () => reabrirPosJogo();
    default: return () => mostrarTemporada();
  }
}

export function navegarPara(fn) {
  pilhaVoltar.push(thunkAtual());
  fn();
}

export function voltarUm() {
  const fn = pilhaVoltar.pop();
  (fn || mostrarTemporada)();
}

// ---------- rede ----------

export function limparAviso() { $("erro").textContent = ""; }

export function ocupado(ligado, texto = "") {
  $("status").setAttribute("aria-busy", ligado ? "true" : "false");
  $("status").textContent = texto;
  $("nova").disabled = ligado;
}

// `aoRecusar`: recebe o motivo quando o servidor recusa o pedido (4xx), no
// lugar do aviso geral
export async function pedir(caminho, opcoes, aoRecusar) {
  try {
    const resp = await fetch(api() + caminho, opcoes);
    if (resp.status === 401) return null;   // conta.js já voltou para o login
    if (aoRecusar && resp.status >= 400 && resp.status < 500) {
      const { detail } = await resp.json().catch(() => ({}));
      aoRecusar(typeof detail === "string" ? detail : "Confira os dados informados");
      return null;
    }
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    return resp.status === 204 ? true : await resp.json();
  } catch (e) {
    $("erro").textContent =
      `Falha em ${caminho} — ${e.message}. A API está rodando? (uvicorn app.main:app --reload)`;
    return null;
  }
}
