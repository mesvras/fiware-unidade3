const GREETING = "Por onde vamos hoje?";
const SUGGESTIONS = ["Roteiro de 3 dias", "Praias para visitar hoje", "Eventos neste fim de semana", "Restaurantes abertos agora"];
const MAX_MESSAGES = 10;
const MAX_LENGTH = 1000;
const KINDS = { hotel: "Hotel", restaurant: "Restaurante", bar: "Bar", event: "Evento", beach: "Praia" };

const list = document.getElementById("mensagens");
const scroller = document.getElementById("historico");
const input = document.getElementById("mensagem");
const send = document.getElementById("enviar");
let conversation = [];
let generation = 0;
let busy = false;

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function append(node) {
  list.append(node);
  const top = node.offsetTop - scroller.offsetTop - 12;
  scroller.scrollTop = node.classList.contains("bot") ? top : scroller.scrollHeight;
  return node;
}

function dayTitle(date) {
  return new Date(`${date}T12:00:00`).toLocaleDateString("pt-BR", { weekday: "long", day: "numeric", month: "long" });
}

function itineraryCards(itinerary) {
  const intro = element("div", "plan-intro");
  intro.append(element("h2", "", itinerary.title));
  if (itinerary.lodging) {
    intro.append(element("p", "", itinerary.lodging.text));
  }
  const days = itinerary.days.map(day => {
    const card = element("section", "day");
    const items = element("ol");
    for (const item of day.items) {
      const row = element("li");
      const text = element("div");
      text.append(element("strong", "", item.title), element("span", "", item.description));
      row.append(element("time", "", item.time), text);
      items.append(row);
    }
    card.append(element("h3", "", dayTitle(day.date)), items);
    return card;
  });
  return [intro, ...days];
}

function disclosure(title, rows) {
  const details = element("details");
  const items = element("ul");
  items.append(...rows);
  details.append(element("summary", "", title), items);
  return details;
}

function sourceRow(source) {
  const row = element("li", "", `${KINDS[source.kind] || source.kind}: ${source.name} `);
  const [longitude, latitude] = source.location || [];
  if (Number.isFinite(longitude) && Number.isFinite(latitude)) {
    const link = element("a", "", "ver no mapa");
    link.href = `https://www.openstreetmap.org/?mlat=${latitude}&mlon=${longitude}#map=17/${latitude}/${longitude}`;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    row.append(link);
  }
  return row;
}

function bot(text, data, failed) {
  const block = element("div", failed ? "bot error" : "bot");
  block.append(element("p", "bubble", text));
  if (data?.itinerary) {
    block.append(...itineraryCards(data.itinerary));
    const open = element("button", "chat-plan-link", "Abrir roteiro completo ↗");
    open.type = "button";
    open.addEventListener("click", () => Dashboard.navigate("plan"));
    block.append(open);
  }
  if (data?.sources?.length) block.append(disclosure("Fontes consultadas", data.sources.map(sourceRow)));
  if (data?.caveats?.length) block.append(disclosure("Ressalvas", data.caveats.map(c => element("li", "", c))));
  return append(block);
}

function suggestions() {
  const chips = element("div", "chips");
  for (const text of SUGGESTIONS) {
    const button = element("button", "", text);
    button.type = "button";
    button.addEventListener("click", () => ask(text));
    chips.append(button);
  }
  return append(chips);
}

function reset() {
  generation += 1;
  conversation = [];
  setBusy(false);
  list.replaceChildren();
  bot(GREETING);
  suggestions();
}

function setBusy(value) {
  busy = value;
  send.disabled = value;
}

function failure(status, retryAfter) {
  if (status === 429) {
    const minutes = Math.ceil((Number(retryAfter) || 60) / 60);
    return `Muitas mensagens em pouco tempo. Tente de novo em cerca de ${minutes} min.`;
  }
  if (status === 403) return "Sua conta não tem acesso ao assistente.";
  if (status === 503) return "O assistente está indisponível no momento. Tente de novo mais tarde.";
  return "Não consegui montar a resposta. Tente perguntar de outra forma.";
}

async function call(messages) {
  return fetch("/v1/itineraries/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${await Auth.token()}` },
    body: JSON.stringify({ messages }),
  });
}

async function ask(raw) {
  const text = raw.trim().slice(0, MAX_LENGTH);
  if (!text || busy) return;
  const current = generation;
  setBusy(true);
  list.querySelector(".chips")?.remove();
  append(element("p", "bubble user", text));
  input.value = "";
  const messages = [...conversation, { role: "user", content: text }].slice(-MAX_MESSAGES);
  const typing = element("div", "typing");
  typing.setAttribute("role", "status");
  typing.setAttribute("aria-label", "O assistente está escrevendo");
  typing.append(element("i"), element("i"), element("i"));
  append(typing);
  try {
    const response = await call(messages);
    if (current !== generation) return;
    if (response.status === 401) {
      Auth.forget();
      await Auth.login();
    }
    if (!response.ok) {
      bot(failure(response.status, response.headers.get("Retry-After")), null, true);
      return;
    }
    const data = await response.json();
    if (current !== generation) return;
    conversation = [...messages, { role: "assistant", content: data.reply.slice(0, MAX_LENGTH) }];
    if (data.itinerary) Dashboard.setItinerary(data.itinerary);
    bot(data.reply, data);
  } catch {
    if (current === generation) bot("Sem conexão com a plataforma. Tente de novo.", null, true);
  } finally {
    typing.remove();
    if (current === generation) setBusy(false);
  }
}

document.getElementById("formulario").addEventListener("submit", event => {
  event.preventDefault();
  ask(input.value);
});
document.getElementById("nova").addEventListener("click", reset);
document.getElementById("sair").addEventListener("click", Auth.logout);

window.Assistant = { ask };
Auth.start().then(() => { Dashboard.start(); reset(); });
