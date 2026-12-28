// A rotina do atleta: a semana no calendário do save, o que dá para marcar
// nela e a carteira. Só desenha e pede; as regras ficam no servidor.

import { $ } from "./nucleo.js";

const valor = new Intl.NumberFormat("pt-BR", {
  style: "currency", currency: "BRL", maximumFractionDigits: 0,
});
// a última escolha do formulário sobrevive ao redesenho da tela
let escolha = { data: null, atividade: "descanso", hora: "14:00" };

export function escapar(v) {
  return String(v ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

// "64 → 65" quando completou o ponto; senão, quanto andou até ele
export function ganhoDoTreino(antes, depois, ganho) {
  if (antes !== depois) return `${antes} → ${depois}`;
  return `${depois} (${ganho > 0 ? `+${Number(ganho).toFixed(2).replace(".", ",")}` : "manteve"})`;
}

const sinal = (n) => (n > 0 ? `+${n}` : `${n}`);

function efeitos(a) {
  const partes = [`energia ${sinal(a.energia)}`];
  if (a.bem_estar) partes.push(`bem-estar ${sinal(a.bem_estar)}`);
  partes.push(a.custo ? valor.format(a.custo) : "sem custo");
  partes.push(`${a.duracao} min`, `até ${a.por_semana}× por semana`);
  return partes.join(" · ");
}

function dia(d, hoje) {
  const itens = [
    ...d.compromissos.map((c) => ({ ...c, clube: true })),
    ...d.atividades,
  ].sort((a, b) => a.inicio_minuto - b.inicio_minuto);
  return `<li class="rotina-dia${hoje ? " hoje" : ""}">
    <strong>${escapar(d.data_fmt)}${hoje ? " · hoje" : ""}</strong>
    ${itens.length ? `<ul>${itens.map((i) => `
      <li class="rotina-item ${i.clube ? "clube" : escapar(i.estado)}">
        <span>${i.hora}–${i.ate}</span>
        <b>${escapar(i.nome)}${i.disputada ? " · disputada" : ""}</b>
        ${i.estado === "agendada"
          ? `<button type="button" class="secondary outline" data-desmarcar="${i.id}" aria-label="Desmarcar ${escapar(i.nome)}, ${escapar(d.data_fmt)}">Desmarcar</button>`
          : i.estado === "concluida" ? "<small>feita</small>"
            : i.estado === "cancelada" ? "<small>não aconteceu</small>" : ""}
      </li>`).join("")}</ul>` : `<p class="vazio">Dia livre</p>`}
  </li>`;
}

function recente(a, nomes) {
  const r = a.resultado || {};
  const partes = [];
  if (a.estado === "cancelada") partes.push(escapar(r.motivo || "Não aconteceu"));
  else {
    if (r.foco) partes.push(`${nomes[r.foco] || escapar(r.foco)} ${ganhoDoTreino(r.antes, r.depois, r.ganho)}`);
    if (r.evolucao) partes.push(`${nomes[r.evolucao.atributo]} ${ganhoDoTreino(r.evolucao.antes, r.evolucao.depois, r.evolucao.ganho)}`);
    if (r.rodadas_lesao !== undefined) partes.push(`lesão: faltam ${r.rodadas_lesao} j`);
    partes.push(`energia ${r.energia}%`);
  }
  return `<li><span>${escapar(a.data)} · ${escapar(a.nome)}</span><strong>${partes.join(" · ")}</strong></li>`;
}

export function htmlRotina(dados, nomes) {
  const r = dados.rotina;
  const dias = r.semana;
  if (!dias.some((d) => d.data === escolha.data)) escolha.data = dias[0]?.data ?? null;
  const horas = Array.from({ length: 68 }, (_, i) => 360 + i * 15)
    .map((m) => `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`);
  const opcao = (v, texto, atual) =>
    `<option value="${escapar(v)}"${v === atual ? " selected" : ""}>${escapar(texto)}</option>`;
  return `
    <article class="carreira-painel rotina">
      <header><div><span class="carreira-kicker">Fora de campo</span><h2>Sua semana</h2></div>
        <span class="carreira-energia">Bem-estar ${dados.jogador.bem_estar}% · ${valor.format(r.saldo)}</span></header>
      ${dias.length ? `
      <form id="rt-form" class="rotina-form">
        <label>Dia<select id="rt-dia">${dias.map((d) => opcao(d.data, d.data_fmt, escolha.data)).join("")}</select></label>
        <label>Horário<select id="rt-hora">${horas.map((h) => opcao(h, h, escolha.hora)).join("")}</select></label>
        <label>Atividade<select id="rt-atividade">${r.catalogo.map((a) => opcao(a.id, a.nome, escolha.atividade)).join("")}</select></label>
        <label id="rt-foco-campo">Foco<select id="rt-foco">${Object.keys(dados.jogador.atributos).map((k) => opcao(k, nomes[k])).join("")}</select></label>
        <button type="submit">Marcar</button>
      </form>
      <small id="rt-efeitos" class="salvo"></small>
      <p id="rt-aviso" class="rotina-aviso" role="alert"></p>
      <ol class="rotina-semana">${dias.map((d, i) => dia(d, i === 0)).join("")}</ol>
      <button id="rt-avancar" type="button" class="secondary">Avançar um dia</button>`
      : `<p class="vazio">A agenda volta com a próxima temporada.</p>`}
      <div class="rotina-extratos">
        <section><h3 class="secao">Últimas atividades</h3>
          ${r.recentes.length ? `<ul class="carreira-eventos">${r.recentes.map((a) => recente(a, nomes)).join("")}</ul>`
            : `<p class="vazio">O que você fizer na semana aparece aqui.</p>`}</section>
        <section><h3 class="secao">Extrato</h3>
          ${r.movimentos.length ? `<ul class="carreira-eventos">${r.movimentos.map((m) => `<li><span>${escapar(m.data)} · ${escapar(m.descricao)}</span><strong>${m.tipo === "entrada" ? "+" : "−"}${valor.format(m.valor)}</strong></li>`).join("")}</ul>`
            : `<p class="vazio">Nenhum lançamento ainda.</p>`}</section>
      </div>
    </article>`;
}

// O `pedir` do núcleo só mostra o código HTTP; aqui a recusa do servidor
// ("Horário ocupado: ...") é a informação que o jogador precisa.
export async function mudar(caminho, opcoes, aoMudar, aviso = "rt-aviso") {
  $(aviso).textContent = "";
  try {
    const resp = await fetch(caminho, opcoes);
    if (resp.status === 401) return;   // conta.js já voltou para o login
    const corpo = await resp.json();
    if (resp.ok) return aoMudar(corpo);
    $(aviso).textContent = typeof corpo.detail === "string"
      ? corpo.detail : "Não foi possível concluir. Confira os dados.";
  } catch {
    $(aviso).textContent = "Sem resposta do servidor. Tente de novo.";
  }
}

export function ligarRotina(simId, dados, { aoMudar, avancarDia }) {
  const form = $("rt-form");
  if (!form) return;
  const base = `/simulacoes/${simId}/carreira-jogador/rotina`;
  const atualizar = () => {
    escolha = { data: $("rt-dia").value, hora: $("rt-hora").value, atividade: $("rt-atividade").value };
    $("rt-foco-campo").hidden = escolha.atividade !== "treino_individual";
    $("rt-efeitos").textContent = efeitos(dados.rotina.catalogo.find((a) => a.id === escolha.atividade));
  };
  form.onchange = atualizar;
  atualizar();
  form.onsubmit = (event) => {
    event.preventDefault();
    mudar(base, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ...escolha,
        foco: escolha.atividade === "treino_individual" ? $("rt-foco").value : null,
      }),
    }, aoMudar);
  };
  document.querySelectorAll("[data-desmarcar]").forEach((b) => {
    b.onclick = () => mudar(`${base}/${b.dataset.desmarcar}`, { method: "DELETE" }, aoMudar);
  });
  $("rt-avancar").onclick = avancarDia;
}
