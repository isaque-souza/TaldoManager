// Propostas de contrato e entrevistas do atleta. Só desenha e pede; quem
// decide o que chega e o que o clube responde é o servidor.

import { $ } from "./nucleo.js";
import { escudo } from "./identidade.js";
import { escapar, mudar } from "./rotina-jogador.js";

const reais = new Intl.NumberFormat("pt-BR", {
  style: "currency", currency: "BRL", maximumFractionDigits: 0,
});
const PAPEIS = {
  titular: "titular", rotacao: "rotação", promessa: "promessa", reserva: "reserva",
};
const ESTADOS = {
  aceita: "aceita", recusada: "recusada", retirada: "o clube desistiu", expirada: "expirou",
};
const RESULTADOS = {
  melhorou: "O clube aceitou o seu pedido e melhorou a proposta.",
  manteve: "O clube não chega ao valor pedido: a proposta de antes é a final.",
  retirou: "O clube achou o pedido alto demais e retirou a proposta.",
  aceita: "Contrato assinado.",
  emprestado: "Empréstimo fechado.",
  saida_aceita: "O clube aceitou ouvir propostas e vai pedir menos por você.",
  saida_dificil: "O clube não quer perder o craque: ouve propostas, mas só pelo preço cheio.",
  emprestimo_pedido: "O clube vai procurar um lugar para você jogar.",
  pedido_desfeito: "Pedido desfeito.",
  recusada: "Proposta recusada.",
};
const TIPOS = {
  renovacao: "renovação", transferencia: "transferência",
  emprestimo: "empréstimo", livre: "contrato",
};
const sinal = (n) => (n > 0 ? `+${n}` : `${n}`);
const anos = (n) => `${n} temporada${n > 1 ? "s" : ""}`;

function efeito(r) {
  const partes = [];
  if (r.fama) partes.push(`fama ${sinal(r.fama)}`);
  if (r.bem_estar) partes.push(`bem-estar ${sinal(r.bem_estar)}`);
  return partes.join(" · ");
}

function aberta(p) {
  const renovacao = p.tipo === "renovacao";
  const emprestimo = p.tipo === "emprestimo";
  const paga = p.tipo === "livre" ? `Luvas de ${reais.format(p.valor)} para você`
    : `Paga ${reais.format(p.valor)} ao seu clube`;
  return `<div class="oportunidade" data-proposta="${p.id}">
    <strong>${escudo(p.clube, 24)} ${escapar(p.clube)} · ${TIPOS[p.tipo]}</strong>
    <p>${emprestimo ? `Até ${p.duracao === "turno" ? "a virada do turno" : "o fim da temporada"} · seu salário continua o mesmo` : `${reais.format(p.salario)} por ano · ${anos(p.anos)}`} · papel esperado: ${PAPEIS[p.papel] || escapar(p.papel)}${emprestimo ? "" : " · multa de 3× o valor de mercado"}</p>
    ${renovacao ? "" : `<p class="salvo">${paga}${p.interesse ? ` · ${escapar(p.interesse)}` : ""}</p>`}
    <p class="salvo">${renovacao ? "Vale até o fim da temporada. Se recusar, você fica sem clube quando o contrato acabar." : "Vale até a próxima rodada."}</p>
    <div class="oportunidade-acoes">
      <button type="button" data-acao="aceitar">Aceitar</button>
      <button type="button" class="secondary outline" data-acao="recusar">Recusar</button>
      ${p.pode_negociar ? `
        <input type="number" min="${p.salario + 1000}" step="1000" value="${Math.round(p.salario * 1.05 / 1000) * 1000 + 1000}" aria-label="Salário anual pedido ao ${escapar(p.clube)}">
        <button type="button" class="secondary" data-acao="negociar">Pedir mais (uma vez)</button>` : ""}
    </div>
  </div>`;
}

function situacao(s) {
  if (s.livre) {
    return `<section><span class="carreira-kicker">Vínculo</span><h2>Sem clube</h2>
      <p>Sem salário até assinar. Você pode fechar com um clube em qualquer época; as propostas aparecem conforme as rodadas passam.</p></section>`;
  }
  if (s.emprestado_por) {
    return `<section><span class="carreira-kicker">Vínculo</span><h2>Emprestado</h2>
      <p>Você é do ${escapar(s.emprestado_por)} e volta ${s.volta_no_fim ? "no fim da temporada" : `antes da rodada ${s.volta_na_rodada}`}.</p></section>`;
  }
  const quando = s.janela_aberta ? "A janela está aberta: os clubes respondem na hora."
    : "As propostas chegam quando a janela abrir.";
  const custo = `fama ${sinal(s.custo_saida.fama)} · bem-estar ${sinal(s.custo_saida.bem_estar)}`;
  return `<section><span class="carreira-kicker">Vínculo</span><h2>Falar com o clube</h2>
    <p class="salvo">${quando}</p>
    <div class="oportunidade-acoes">
      ${s.pediu_saida
        ? `<span>Você pediu para sair.</span><button type="button" class="secondary outline" data-pedido="transferencia" data-desfazer="1">Desfazer pedido</button>`
        : `<button type="button" class="secondary" data-pedido="transferencia" ${s.motivo_saida ? "disabled" : ""}>Pedir para sair</button><small class="salvo">${s.motivo_saida ? escapar(s.motivo_saida) : custo}</small>`}
    </div>
    <div class="oportunidade-acoes">
      ${s.pediu_emprestimo
        ? `<span>Você pediu um empréstimo (${s.pediu_emprestimo === "turno" ? "até a virada do turno" : "temporada"}).</span><button type="button" class="secondary outline" data-pedido="emprestimo" data-desfazer="1">Desfazer pedido</button>`
        : s.motivo_emprestimo
          ? `<button type="button" class="secondary" disabled>Pedir empréstimo</button><small class="salvo">${escapar(s.motivo_emprestimo)}</small>`
          : `<button type="button" class="secondary" data-pedido="emprestimo">Pedir empréstimo</button>
             <select id="op-duracao" aria-label="Duração do empréstimo"><option value="temporada">até o fim da temporada</option><option value="turno">até a virada do turno</option></select>`}
    </div></section>`;
}

export function htmlOportunidades(dados) {
  const abertas = dados.propostas.filter((p) => p.estado === "aberta");
  const passadas = dados.propostas.filter((p) => p.estado !== "aberta").slice(0, 5);
  const e = dados.entrevista;
  const aviso = RESULTADOS[dados.resultado] || "";
  const s = dados.situacao;
  if (!dados.propostas.length && !e && !aviso && !s) return "";
  return `
    <article class="carreira-painel oportunidades">
      <p id="op-resultado" role="status">${aviso}</p>
      <p id="op-aviso" class="rotina-aviso" role="alert"></p>
      ${e ? `<section><span class="carreira-kicker">Imprensa</span><h2>${escapar(e.pergunta)}</h2>
        <div class="entrevista-respostas" data-entrevista="${e.id}">${e.respostas.map((r) => `
          <button type="button" class="secondary outline" data-resposta="${escapar(r.id)}">${escapar(r.texto)}<small>${efeito(r)}</small></button>`).join("")}</div></section>` : ""}
      ${dados.propostas.length ? `<section><span class="carreira-kicker">Mercado</span><h2>Propostas</h2>
        ${abertas.map(aberta).join("") || `<p class="vazio">Nenhuma proposta aberta.</p>`}
        ${passadas.length ? `<ul class="carreira-eventos">${passadas.map((p) => `<li><span>${escapar(p.recebida_fmt)} · ${escapar(p.clube)}${p.tipo === "transferencia" ? "" : ` (${TIPOS[p.tipo]})`}</span><strong>${reais.format(p.salario)} · ${ESTADOS[p.estado] || escapar(p.estado)}</strong></li>`).join("")}</ul>` : ""}</section>` : ""}
      ${s ? situacao(s) : ""}
    </article>`;
}

export function ligarOportunidades(simId, aoMudar) {
  const base = `/simulacoes/${simId}/carreira-jogador`;
  const enviar = (caminho, corpo) => mudar(`${base}/${caminho}`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(corpo),
  }, aoMudar, "op-aviso");

  document.querySelectorAll("[data-proposta] [data-acao]").forEach((b) => {
    b.onclick = () => {
      const caixa = b.closest("[data-proposta]");
      const corpo = { acao: b.dataset.acao };
      if (corpo.acao === "negociar") corpo.salario = Number(caixa.querySelector("input").value);
      enviar(`propostas/${caixa.dataset.proposta}`, corpo);
    };
  });
  document.querySelectorAll("[data-pedido]").forEach((b) => {
    b.onclick = () => {
      const corpo = { tipo: b.dataset.pedido, desfazer: Boolean(b.dataset.desfazer) };
      if (corpo.tipo === "emprestimo" && !corpo.desfazer) corpo.duracao = $("op-duracao").value;
      enviar("pedidos", corpo);
    };
  });
  document.querySelectorAll("[data-entrevista] [data-resposta]").forEach((b) => {
    b.onclick = () => enviar(
      `entrevista/${b.closest("[data-entrevista]").dataset.entrevista}`,
      { resposta: b.dataset.resposta },
    );
  });
}
