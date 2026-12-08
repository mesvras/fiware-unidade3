// Painel do turista. Todos os números e nomes exibidos vêm da API.
const Dashboard = (() => {
  const ZONE = "America/Fortaleza";
  const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
  const picksKey = "natal-saved-picks";
  const assistantCollapsedKey = "natal-assistant-collapsed";
  const state = {
    beaches: [], statuses: [], events: [], restaurants: [],
    selectedBeach: null, eventDay: "all", foodFilter: "all",
    historyHours: 24, historyMetric: "turbidity", historyPoint: null,
    history: null, historyRequest: 0, itinerary: null, picks: readPicks(),
    lastView: "home", loadState: { beaches: "loading", events: "loading", restaurants: "loading" },
  };

  if ("scrollRestoration" in history) history.scrollRestoration = "manual";
  window.addEventListener("pageshow", () => {
    document.querySelector(".content-shell").scrollTop = 0;
    window.scrollTo(0, 0);
  });

  function element(tag, className, content) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (content !== undefined) node.textContent = content;
    return node;
  }

  function action(label, className, onClick) {
    const node = element("button", className, label);
    node.type = "button";
    node.addEventListener("click", onClick);
    return node;
  }

  function readPicks() {
    try {
      const data = JSON.parse(sessionStorage.getItem(picksKey) || "[]");
      return Array.isArray(data) ? data.filter(p => p && typeof p.id === "string" && typeof p.name === "string").slice(0, 30) : [];
    } catch {
      return [];
    }
  }

  function persistPicks() {
    try { sessionStorage.setItem(picksKey, JSON.stringify(state.picks)); } catch { /* A página continua utilizável. */ }
    const badge = document.getElementById("saved-count");
    badge.textContent = state.picks.length;
    badge.hidden = !state.picks.length;
  }

  function localParts(date = new Date()) {
    const parts = new Intl.DateTimeFormat("en-US", {
      timeZone: ZONE, year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hourCycle: "h23",
    }).formatToParts(date);
    return Object.fromEntries(parts.map(p => [p.type, p.value]));
  }

  function localDay(date = new Date()) {
    const p = localParts(date);
    return `${p.year}-${p.month}-${p.day}`;
  }

  function dayLabel(value, options = { weekday: "short", day: "numeric", month: "short" }) {
    return new Intl.DateTimeFormat("pt-BR", { timeZone: ZONE, ...options }).format(new Date(value));
  }

  function hourLabel(value) {
    return new Intl.DateTimeFormat("pt-BR", { timeZone: ZONE, hour: "2-digit", minute: "2-digit" }).format(new Date(value));
  }

  function mapLink(location) {
    if (!Array.isArray(location) || location.length < 2 || !location.slice(0, 2).every(Number.isFinite)) return null;
    const [lon, lat] = location;
    const link = element("a", "inline-link", "Ver no mapa ↗");
    link.href = `https://www.openstreetmap.org/?mlat=${lat}&mlon=${lon}#map=17/${lat}/${lon}`;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    return link;
  }

  async function get(path) {
    const response = await fetch(path, { headers: { Authorization: `Bearer ${await Auth.token()}` } });
    if (response.status === 401) {
      Auth.forget();
      await Auth.login();
      return null;
    }
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
  }

  function errorIn(target, message, retry) {
    const box = element("div", "empty-state");
    box.append(element("p", "", message), action("Tentar novamente", "outline-button", retry));
    target.replaceChildren(box);
  }

  function renderHome() {
    const beachValue = document.getElementById("home-beaches-value");
    const beachDetail = document.getElementById("home-beaches-detail");
    if (state.loadState.beaches === "error") {
      beachValue.textContent = "Dados indisponíveis";
      beachDetail.textContent = "Abra Praias para tentar novamente.";
    } else if (state.loadState.beaches === "ready") {
      const proper = state.beaches.filter(beach => {
        const status = beachStatus(beach.id);
        return status?.basis === "report" && status.status === "proper";
      }).length;
      beachValue.textContent = `${state.beaches.length} ${state.beaches.length === 1 ? "praia" : "praias"}`;
      beachDetail.textContent = `${proper} ${proper === 1 ? "própria" : "próprias"} para banho por laudo vigente`;
    }

    const eventValue = document.getElementById("home-events-value");
    const eventDetail = document.getElementById("home-events-detail");
    if (state.loadState.events === "error") {
      eventValue.textContent = "Agenda indisponível";
      eventDetail.textContent = "Abra Eventos para tentar novamente.";
    } else if (state.loadState.events === "ready") {
      eventValue.textContent = `${state.events.length} ${state.events.length === 1 ? "evento" : "eventos"}`;
      eventDetail.textContent = state.events.length ? (state.events[0].name || "Próximos dias") : "Nada na agenda por enquanto";
    }

    const restaurantValue = document.getElementById("home-restaurants-value");
    const restaurantDetail = document.getElementById("home-restaurants-detail");
    if (state.loadState.restaurants === "error") {
      restaurantValue.textContent = "Dados indisponíveis";
      restaurantDetail.textContent = "Abra Restaurantes para tentar novamente.";
    } else if (state.loadState.restaurants === "ready") {
      const open = state.restaurants.filter(restaurant => openNow(restaurant)).length;
      restaurantValue.textContent = `${state.restaurants.length} ${state.restaurants.length === 1 ? "restaurante" : "restaurantes"}`;
      restaurantDetail.textContent = `${open} ${open === 1 ? "aberto" : "abertos"} agora, segundo os horários cadastrados`;
    }
  }

  function startHomeSlideshow() {
    const slideshow = document.getElementById("home-slideshow");
    const slides = [...slideshow.querySelectorAll(".home-slide")];
    const toggle = document.getElementById("home-slide-toggle");
    const count = document.getElementById("home-slide-count");
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let current = 0;
    let paused = reducedMotion.matches;
    let lastChange = Date.now();

    function show(next) {
      current = (next + slides.length) % slides.length;
      slides.forEach((slide, index) => {
        const active = index === current;
        slide.classList.toggle("is-active", active);
        slide.inert = !active;
        slide.setAttribute("aria-hidden", String(!active));
      });
      count.textContent = `${current + 1} / ${slides.length}`;
      lastChange = Date.now();
    }

    function setPaused(value) {
      paused = value;
      toggle.textContent = value ? "Reproduzir" : "Pausar";
      toggle.setAttribute("aria-pressed", String(value));
      lastChange = Date.now();
    }

    document.getElementById("home-slide-previous").addEventListener("click", () => show(current - 1));
    document.getElementById("home-slide-next").addEventListener("click", () => show(current + 1));
    toggle.addEventListener("click", () => setPaused(!paused));
    reducedMotion.addEventListener("change", event => { if (event.matches) setPaused(true); });
    window.setInterval(() => {
      if (paused || document.hidden || document.body.dataset.view !== "home") return;
      if (slides[current].contains(document.activeElement)) return;
      if (Date.now() - lastChange >= 6500) show(current + 1);
    }, 1000);
    show(0);
    setPaused(paused);
  }

  function pickButton(kind, item) {
    const saved = state.picks.some(p => p.kind === kind && p.id === item.id);
    const button = action(saved ? "Remover da lista" : "Guardar para o roteiro", saved ? "outline-button saved" : "outline-button", () => {
      if (saved) state.picks = state.picks.filter(p => !(p.kind === kind && p.id === item.id));
      else state.picks = [...state.picks, { kind, id: item.id, name: item.name }].slice(-30);
      persistPicks();
      renderBeach();
      renderEvents();
      renderRestaurants();
      renderPlan();
    });
    button.setAttribute("aria-pressed", String(saved));
    return button;
  }

  function beachState(status) {
    if (!status) return { label: "Sem leitura", tone: "unknown", detail: "Não foi possível conferir a condição de banho." };
    if (status.basis === "report" && status.status === "proper") {
      return { label: "Própria por laudo", tone: "proper", detail: "Laudo oficial vigente indica banho próprio." };
    }
    if (status.basis === "report" && status.status === "improper") {
      return { label: "Imprópria por laudo", tone: "improper", detail: "Laudo oficial vigente indica banho impróprio." };
    }
    if (status.basis === "estimate") {
      return { label: status.status === "alert" ? "Alerta estimado" : "Estimativa sem liberação",
               tone: "estimate", detail: "Estimativa dos sensores. Não substitui o laudo oficial nem libera o banho." };
    }
    return { label: "Sem laudo vigente", tone: "unknown", detail: "Dados insuficientes para afirmar se o banho está próprio." };
  }

  function beachStatus(id) { return state.statuses.find(s => s.id === id); }

  function beachIcon(tone) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 36 36");
    svg.setAttribute("aria-hidden", "true");
    svg.classList.add("beach-icon");
    const shape = document.createElementNS(svg.namespaceURI, tone === "improper" ? "rect" : "circle");
    const shapeAttributes = tone === "improper"
      ? { x: 4, y: 4, width: 28, height: 28, rx: 4 }
      : { cx: 18, cy: 18, r: 14 };
    for (const [name, value] of Object.entries(shapeAttributes)) shape.setAttribute(name, value);
    shape.classList.add("beach-icon-shape");
    const mark = document.createElementNS(svg.namespaceURI, "path");
    mark.setAttribute("d", {
      proper: "M11 18.5l5 5 9-10",
      improper: "M12 12l12 12m0-12L12 24",
      estimate: "M18 10v10m0 5v.5",
      unknown: "M12 18h12",
    }[tone] || "M12 18h12");
    mark.classList.add("beach-icon-mark");
    svg.append(shape, mark);
    return svg;
  }

  function beachWave(count) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", `0 0 ${count * 144} 150`);
    svg.setAttribute("preserveAspectRatio", "none");
    svg.setAttribute("aria-hidden", "true");
    svg.classList.add("beach-wave");
    const path = document.createElementNS(svg.namespaceURI, "path");
    let d = "M0 112";
    for (let segment = 0; segment < count * 2; segment++) {
      const x = segment * 72;
      const bend = segment % 2 ? -6 : 6;
      d += ` C${x + 24} ${112 + bend} ${x + 48} ${112 + bend} ${x + 72} 112`;
    }
    path.setAttribute("d", d);
    svg.append(path);
    return svg;
  }

  function renderBeach() {
    const target = document.getElementById("beach-panel");
    if (!state.beaches.length) {
      target.replaceChildren(element("p", "empty-copy", "Nenhuma praia cadastrada para mostrar no momento."));
      return;
    }
    const proper = state.beaches.filter(b => {
      const s = beachStatus(b.id);
      return s?.basis === "report" && s.status === "proper";
    }).length;
    const selected = state.beaches.find(b => b.id === state.selectedBeach) || state.beaches[0];
    state.selectedBeach = selected.id;
    const status = beachStatus(selected.id);
    const current = beachState(status);
    const heading = element("div", "beach-summary");
    const summary = proper === 0 ? "Nenhuma praia com laudo próprio para banho"
      : `${proper} de ${state.beaches.length} ${state.beaches.length === 1 ? "praia" : "praias"} ${proper === 1 ? "está própria" : "estão próprias"} para banho`;
    heading.append(element("h2", "", summary),
                   element("p", "", "Só laudos vigentes entram nessa conta."));
    const strip = element("div", "beach-strip");
    strip.setAttribute("role", "group");
    strip.setAttribute("aria-label", "Selecionar praia");
    const track = element("div", "beach-track");
    track.style.minWidth = `${state.beaches.length * 132}px`;
    track.style.gridTemplateColumns = `repeat(${state.beaches.length}, minmax(0, 1fr))`;
    track.append(beachWave(state.beaches.length));
    for (const beach of state.beaches) {
      const info = beachState(beachStatus(beach.id));
      const button = action("", `beach-stop ${info.tone}`, () => {
        const scrollLeft = strip.scrollLeft;
        state.selectedBeach = beach.id;
        renderBeach();
        const updated = target.querySelector(".beach-strip");
        updated.scrollLeft = scrollLeft;
        updated.querySelector('[aria-pressed="true"]')?.focus({ preventScroll: true });
        loadHistory();
      });
      button.append(element("strong", "", beach.name), element("small", "", info.label), beachIcon(info.tone));
      button.setAttribute("aria-pressed", String(beach.id === selected.id));
      track.append(button);
    }
    strip.append(track);
    const detail = element("div", "beach-detail");
    const copy = element("div");
    copy.append(element("span", `status-badge ${current.tone}`, current.label),
                element("h3", "", selected.name),
                element("p", "", current.detail));
    if (status?.basis === "report" && status.validUntil) {
      copy.append(element("p", "fine-print", `Laudo vigente até ${dayLabel(status.validUntil, { day: "numeric", month: "long" })}, ${hourLabel(status.validUntil)}.`));
    } else if (status?.basis === "estimate" && status.validUntil) {
      copy.append(element("p", "fine-print", `Estimativa válida até ${hourLabel(status.validUntil)}; consulte o boletim oficial antes de entrar na água.`));
    }
    const address = selected.address;
    if (address?.addressLocality) copy.append(element("p", "fine-print", address.addressLocality));
    const controls = element("div", "card-actions");
    controls.append(pickButton("beach", selected));
    const link = mapLink(selected.location);
    if (link) controls.append(link);
    detail.append(copy, controls);
    const previousScroll = target.querySelector(".beach-strip")?.scrollLeft || 0;
    target.replaceChildren(heading, strip, detail);
    strip.scrollLeft = previousScroll;
  }

  async function loadBeaches() {
    const target = document.getElementById("beach-panel");
    try {
      const [beaches, statuses] = await Promise.all([
        get("/v1/beaches?limit=100"),
        get("/v1/bathing-status?limit=100"),
      ]);
      state.beaches = Array.isArray(beaches) ? beaches : [];
      state.statuses = Array.isArray(statuses) ? statuses : [];
      state.loadState.beaches = "ready";
      renderBeach();
      loadHistory();
      renderHome();
    } catch {
      state.loadState.beaches = "error";
      errorIn(target, "Não foi possível carregar as condições das praias.", loadBeaches);
      errorIn(document.getElementById("beach-history-content"), "Histórico indisponível enquanto as praias não carregam.", loadBeaches);
      renderHome();
    }
  }

  function chart(title, rows, metric, unit, color, interval) {
    const card = element("div", "history-chart");
    card.append(element("h3", "", title));
    const points = rows.filter(row => Number.isFinite(row[metric]));
    if (!points.length) {
      card.append(element("p", "empty-copy", "Sem medições neste período."));
      return card;
    }
    const max = Math.max(...points.map(row => row[metric]), 1);
    const start = new Date(interval.start).getTime();
    const end = new Date(interval.end).getTime();
    const x = row => 25 + (new Date(row.time).getTime() - start) / (end - start) * 570;
    const y = row => 130 - row[metric] / max * 108;
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 620 150");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", `${title}: ${points.length} medições entre ${dayLabel(interval.start)} e ${dayLabel(interval.end)}.`);
    for (const height of [22, 76, 130]) {
      const grid = document.createElementNS(svg.namespaceURI, "line");
      for (const [key, value] of Object.entries({ x1: 25, x2: 595, y1: height, y2: height })) grid.setAttribute(key, value);
      grid.setAttribute("class", "history-grid-line");
      svg.append(grid);
    }
    const path = document.createElementNS(svg.namespaceURI, "path");
    path.setAttribute("d", points.map((row, index) => `${index ? "L" : "M"}${x(row).toFixed(2)} ${y(row).toFixed(2)}`).join(" "));
    path.setAttribute("fill", "none");
    path.setAttribute("stroke", color);
    path.setAttribute("stroke-width", "3");
    path.setAttribute("stroke-linecap", "round");
    path.setAttribute("stroke-linejoin", "round");
    svg.append(path);
    for (const row of points) {
      const dot = document.createElementNS(svg.namespaceURI, "circle");
      dot.setAttribute("cx", x(row).toFixed(2));
      dot.setAttribute("cy", y(row).toFixed(2));
      dot.setAttribute("r", "3.5");
      dot.setAttribute("fill", color);
      svg.append(dot);
    }
    card.append(svg);
    const axis = element("div", "history-axis");
    axis.append(element("span", "", dayLabel(interval.start, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })),
                element("span", "", `0–${Number(max.toFixed(1))} ${unit}`),
                element("span", "", dayLabel(interval.end, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })));
    card.append(axis);
    const latest = points.at(-1);
    card.append(element("p", "history-latest", `Última medição: ${latest[metric]} ${unit}, ${dayLabel(latest.time, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}.`));
    const details = element("details", "history-data");
    details.append(element("summary", "", `Ver ${points.length} medições`));
    const table = element("table");
    const header = element("tr");
    header.append(element("th", "", "Data e hora"), element("th", "", unit));
    table.append(element("thead"));
    table.tHead.append(header);
    const body = element("tbody");
    for (const row of points) {
      const line = element("tr");
      line.append(element("td", "", dayLabel(row.time, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })),
                  element("td", "", String(row[metric])));
      body.append(line);
    }
    table.append(body);
    details.append(table);
    card.append(details);
    return card;
  }

  function renderHistory() {
    const target = document.getElementById("beach-history-content");
    const data = state.history;
    if (!data) return;
    const point = data.water.find(item => item.pointId === state.historyPoint) || data.water[0];
    if (point) state.historyPoint = point.pointId;
    const content = [];
    if (data.water.length) {
      const controls = element("div", "history-controls");
      const pointChoices = element("div", "segmented");
      pointChoices.setAttribute("aria-label", "Ponto de coleta");
      for (const item of data.water) {
        const button = action(item.pointName, "", () => { state.historyPoint = item.pointId; renderHistory(); });
        button.setAttribute("aria-pressed", String(item.pointId === state.historyPoint));
        pointChoices.append(button);
      }
      const metricChoices = element("div", "segmented");
      metricChoices.setAttribute("aria-label", "Medição da água");
      for (const [key, label] of [["turbidity", "Turbidez"], ["salinity", "Salinidade"]]) {
        const button = action(label, "", () => { state.historyMetric = key; renderHistory(); });
        button.setAttribute("aria-pressed", String(key === state.historyMetric));
        metricChoices.append(button);
      }
      controls.append(pointChoices, metricChoices);
      content.push(controls);
    }
    const charts = element("div", "history-charts");
    if (point) charts.append(chart(state.historyMetric === "turbidity" ? "Turbidez da água" : "Salinidade da água",
                                  point.measurements, state.historyMetric, state.historyMetric === "turbidity" ? "NTU" : "PSU",
                                  "#2d5a48", data.interval));
    if (data.rain) charts.append(chart("Chuva na estação vinculada", data.rain.measurements,
                                      "precipitation", "mm", "#a94b29", data.interval));
    if (!point && !data.rain) content.push(element("p", "empty-copy", "Esta praia não tem pontos de coleta nem estação vinculada."));
    else content.push(charts);
    target.replaceChildren(...content);
  }

  async function loadHistory() {
    const beachId = state.selectedBeach;
    if (!beachId) return;
    const request = ++state.historyRequest;
    state.history = null;
    state.historyPoint = null;
    const target = document.getElementById("beach-history-content");
    const beach = state.beaches.find(item => item.id === beachId);
    document.getElementById("history-beach").textContent = `${beach?.name || "Praia"} · leituras dos sensores, sem classificação oficial de banho.`;
    target.replaceChildren(element("p", "loading-copy", "Buscando séries no QuantumLeap…"));
    try {
      const data = await get(`/v1/beaches/${encodeURIComponent(beachId)}/history?hours=${state.historyHours}`);
      if (request !== state.historyRequest || !data) return;
      state.history = data;
      renderHistory();
    } catch {
      if (request === state.historyRequest) errorIn(target, "Não foi possível carregar o histórico desta praia.", loadHistory);
    }
  }

  function eventDate(event) { return event.startDate ? localDay(new Date(event.startDate)) : null; }

  function renderEventFilters() {
    const target = document.getElementById("event-filters");
    const days = [...new Set(state.events.map(eventDate).filter(Boolean))].slice(0, 3);
    const choices = [["all", "Todos"], ...days.map(d => [d, dayLabel(`${d}T12:00:00-03:00`, { weekday: "short", day: "numeric" })])];
    target.replaceChildren(...choices.map(([key, label]) => {
      const button = action(label, "", () => { state.eventDay = key; renderEventFilters(); renderEvents(); });
      button.setAttribute("aria-pressed", String(state.eventDay === key));
      return button;
    }));
  }

  function renderEvents() {
    const target = document.getElementById("event-list");
    const events = state.events.filter(e => state.eventDay === "all" || eventDate(e) === state.eventDay).slice(0, 6);
    if (!events.length) {
      target.replaceChildren(element("p", "empty-copy", "Nenhum evento cadastrado para este período."));
      return;
    }
    target.replaceChildren(...events.map(event => {
      const card = element("article", "event-card");
      const date = element("div", "event-date");
      date.append(element("strong", "", event.startDate ? hourLabel(event.startDate) : "Horário a confirmar"),
                  element("span", "", event.startDate ? dayLabel(event.startDate) : "Data a confirmar"));
      const body = element("div", "event-body");
      body.append(element("h2", "", event.name || "Evento"),
                  element("p", "", event.venueName || event.address?.addressLocality || "Local não informado"));
      let price = "Preço não informado";
      if (event.isAccessibleForFree === true) price = "Entrada gratuita";
      else if (Number.isFinite(event.eventPriceFrom?.value)) {
        price = `A partir de ${new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" }).format(event.eventPriceFrom.value)}`;
      }
      body.append(element("p", "event-price", price));
      const controls = element("div", "card-actions");
      controls.append(pickButton("event", event));
      const link = mapLink(event.location);
      if (link) controls.append(link);
      body.append(controls);
      card.append(date, body);
      return card;
    }));
  }

  async function loadEvents() {
    const target = document.getElementById("event-list");
    try {
      const today = localDay();
      const end = localDay(new Date(Date.now() + 8 * 86400000));
      const events = await get(`/v1/events?from=${today}&to=${end}&limit=100`);
      state.events = (Array.isArray(events) ? events : []).filter(e =>
        !e.eventStatus?.includes("cancelled") && (!e.endDate || new Date(e.endDate) > new Date()));
      state.loadState.events = "ready";
      renderEventFilters();
      renderEvents();
      renderHome();
    } catch {
      state.loadState.events = "error";
      errorIn(target, "Não foi possível carregar a agenda.", loadEvents);
      renderHome();
    }
  }

  function openNow(venue, now = new Date()) {
    const specs = Array.isArray(venue.openingHoursSpecification) ? venue.openingHoursSpecification : [];
    if (!specs.length) return null;
    const p = localParts(now);
    const minute = Number(p.hour) * 60 + Number(p.minute);
    const weekday = new Intl.DateTimeFormat("en-US", { timeZone: ZONE, weekday: "long" }).format(now);
    const previous = WEEKDAYS[(WEEKDAYS.indexOf(weekday) + 6) % 7];
    return specs.some(spec => {
      const days = Array.isArray(spec.dayOfWeek) ? spec.dayOfWeek : [spec.dayOfWeek];
      if (!/^\d{2}:\d{2}$/.test(spec.opens || "") || !/^\d{2}:\d{2}$/.test(spec.closes || "")) return false;
      const start = Number(spec.opens.slice(0, 2)) * 60 + Number(spec.opens.slice(3));
      const end = Number(spec.closes.slice(0, 2)) * 60 + Number(spec.closes.slice(3));
      return end > start ? days.includes(weekday) && start <= minute && minute < end
        : (days.includes(weekday) && minute >= start) || (days.includes(previous) && minute < end);
    });
  }

  function renderRestaurants() {
    const target = document.getElementById("restaurant-list");
    const venues = state.restaurants.filter(r => state.foodFilter !== "open" || openNow(r)).slice(0, 8);
    if (!venues.length) {
      target.replaceChildren(element("p", "empty-copy", state.foodFilter === "open"
        ? "Nenhum restaurante cadastrado aparece aberto neste horário. Veja todos para planejar a próxima refeição."
        : "Nenhum restaurante cadastrado para mostrar no momento."));
      return;
    }
    target.replaceChildren(...venues.map(venue => {
      const card = element("article", "restaurant-card");
      const open = openNow(venue);
      card.append(element("span", `restaurant-state ${open ? "open" : ""}`,
                          open === null ? "Horário não informado" : open ? "Aberto agora" : "Fechado agora"),
                  element("h2", "", venue.name || "Restaurante"));
      const cuisine = Array.isArray(venue.cuisine) ? venue.cuisine.join(", ") : venue.cuisine;
      card.append(element("p", "", cuisine || "Cozinha não informada"),
                  element("p", "fine-print", venue.address?.addressLocality || venue.address?.streetAddress || "Endereço não informado"));
      if (venue.priceRange) card.append(element("p", "price-range", `Faixa de preço ${venue.priceRange}`));
      const controls = element("div", "card-actions");
      controls.append(pickButton("restaurant", venue));
      const link = mapLink(venue.location);
      if (link) controls.append(link);
      card.append(controls);
      return card;
    }));
  }

  async function loadRestaurants() {
    const target = document.getElementById("restaurant-list");
    try {
      const venues = await get("/v1/restaurants?limit=100");
      state.restaurants = Array.isArray(venues) ? venues : [];
      state.loadState.restaurants = "ready";
      renderRestaurants();
      renderHome();
    } catch {
      state.loadState.restaurants = "error";
      errorIn(target, "Não foi possível carregar os restaurantes.", loadRestaurants);
      renderHome();
    }
  }

  function planText() {
    const lines = [];
    if (state.itinerary) {
      lines.push(state.itinerary.title);
      if (state.itinerary.lodging) lines.push(`Hospedagem: ${state.itinerary.lodging.text}`);
      for (const day of state.itinerary.days) {
        lines.push("", dayLabel(`${day.date}T12:00:00-03:00`, { weekday: "long", day: "numeric", month: "long" }));
        for (const item of day.items) lines.push(`${item.time} — ${item.title}. ${item.description}`);
      }
    }
    if (state.picks.length) {
      lines.push("", "Lugares guardados para considerar:");
      for (const pick of state.picks) lines.push(`• ${pick.name}`);
    }
    return lines.join("\n").trim();
  }

  function renderPlan() {
    const target = document.getElementById("plan-content");
    const itinerary = state.itinerary;
    const subtitle = document.getElementById("plan-subtitle");
    subtitle.textContent = itinerary ? "Confira os detalhes antes de sair." : "Sugestões e lugares guardados.";
    const content = [];
    if (itinerary) {
      const intro = element("div", "plan-toolbar");
      intro.append(element("h2", "", itinerary.title));
      intro.append(action("Copiar roteiro", "primary-button", async () => {
        try {
          await navigator.clipboard.writeText(planText());
          document.getElementById("plan-feedback").textContent = "Roteiro copiado.";
        } catch {
          document.getElementById("plan-feedback").textContent = "Não foi possível copiar. Selecione o texto do roteiro.";
        }
      }));
      content.push(intro, element("p", "fine-print", itinerary.lodging?.text || ""));
      const grid = element("div", "plan-grid");
      for (const day of itinerary.days) {
        const card = element("section", "plan-day");
        card.append(element("h3", "", dayLabel(`${day.date}T12:00:00-03:00`, { weekday: "long", day: "numeric", month: "long" })));
        const items = element("ol");
        for (const item of day.items) {
          const row = element("li");
          row.append(element("time", "", item.time));
          const description = element("div");
          description.append(element("strong", "", item.title), element("p", "", item.description));
          row.append(description);
          items.append(row);
        }
        card.append(items);
        grid.append(card);
      }
      content.push(grid);
    } else {
      const empty = element("div", "plan-empty");
      empty.append(element("h2", "", "Comece por aqui."),
                   element("p", "", "Diga quantos dias você tem e do que gosta."),
                   action("Pedir um roteiro de 3 dias", "primary-button", () => {
                     navigate("assistant");
                     window.Assistant?.ask("Roteiro de 3 dias");
                   }));
      content.push(empty);
    }
    const saved = element("section", "saved-section");
    saved.append(element("h2", "", "Lugares guardados"),
                 element("p", "fine-print", "Guardados nesta sessão do navegador."));
    if (state.picks.length) {
      const list = element("ul", "saved-list");
      for (const pick of state.picks) {
        const row = element("li");
        row.append(element("span", "", pick.name),
                   action("Remover", "text-button", () => {
                     state.picks = state.picks.filter(p => !(p.kind === pick.kind && p.id === pick.id));
                     persistPicks();
                     renderPlan(); renderBeach(); renderEvents(); renderRestaurants();
                   }));
        list.append(row);
      }
      saved.append(list);
    } else saved.append(element("p", "empty-copy", "Nenhum lugar guardado ainda."));
    content.push(saved);
    const feedback = element("p", "sr-only", "");
    feedback.id = "plan-feedback";
    feedback.setAttribute("role", "status");
    target.replaceChildren(...content, feedback);
  }

  let profileLoaded = false;
  let profileLoading = false;

  async function loadProfile() {
    if (profileLoaded || profileLoading) return;
    profileLoading = true;
    const target = document.getElementById("profile-content");
    target.replaceChildren(element("p", "loading-copy", "Carregando seus dados…"));
    try {
      const profile = await Auth.profile();
      const field = key => typeof profile[key] === "string" ? profile[key].trim() : "";
      const fullName = field("name") || [field("given_name"), field("family_name")].filter(Boolean).join(" ");
      const username = field("preferred_username");
      const email = field("email");
      if (!fullName && !username && !email) throw new Error("perfil sem dados públicos");
      const displayName = fullName || username || email;
      const initials = displayName.split(/\s+/).slice(0, 2).map(part => part[0]).join("").toLocaleUpperCase("pt-BR");
      const sheet = element("div", "profile-sheet");
      const monogram = element("span", "profile-monogram", initials);
      monogram.setAttribute("aria-hidden", "true");
      const identity = element("div", "profile-identity");
      identity.append(element("h2", "", displayName), element("p", "", "Conta conectada"));
      sheet.append(monogram, identity);
      const details = element("dl", "profile-details");
      for (const [label, value] of [["E-mail", email], ["Nome de usuário", username]]) {
        const row = element("div");
        row.append(element("dt", "", label), element("dd", "", value || "Não informado"));
        details.append(row);
      }
      target.replaceChildren(sheet, details);
      profileLoaded = true;
    } catch {
      errorIn(target, "Não foi possível carregar seus dados de perfil.", loadProfile);
    } finally {
      profileLoading = false;
    }
  }

  const viewHashes = { home: "inicio", beaches: "praias", events: "eventos", restaurants: "restaurantes",
                       plan: "roteiro", profile: "perfil", assistant: "assistente" };

  function viewFromHash() {
    return Object.keys(viewHashes).find(view => `#${viewHashes[view]}` === location.hash) || "home";
  }

  function setAssistantCollapsed(collapsed) {
    document.body.classList.toggle("assistant-collapsed", collapsed);
    document.getElementById("assistant-toggle").setAttribute("aria-expanded", String(!collapsed));
    const reopen = document.getElementById("assistant-reopen");
    reopen.hidden = !collapsed;
    reopen.setAttribute("aria-expanded", String(!collapsed));
    try { sessionStorage.setItem(assistantCollapsedKey, String(collapsed)); } catch { /* O painel segue utilizável. */ }
  }

  function navigate(view, push = true) {
    const selected = Object.hasOwn(viewHashes, view) ? view : "home";
    if (selected === "assistant") setAssistantCollapsed(false);
    if (selected !== "assistant") state.lastView = selected;
    document.body.dataset.view = selected;
    for (const page of ["home", "beaches", "events", "restaurants", "plan", "profile"]) {
      document.getElementById(`${page}-view`).hidden = page !== (selected === "assistant" ? state.lastView : selected);
    }
    document.querySelectorAll(".desktop-nav [data-nav], .mobile-nav [data-nav], .header-end [data-nav]").forEach(button => {
      if (button.dataset.nav === selected) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    });
    document.getElementById("assistant-launch").textContent = selected === "assistant" ? "Voltar" : "Assistente";
    document.querySelector(".content-shell").scrollTop = 0;
    window.scrollTo(0, 0);
    if (push && location.hash !== `#${viewHashes[selected]}`) history.pushState({ view: selected }, "", `#${viewHashes[selected]}`);
    if (selected === "assistant") document.getElementById("mensagem").focus();
    if (selected === "profile") loadProfile();
  }

  function start() {
    const todayLabel = dayLabel(new Date(), {
      weekday: "long", day: "numeric", month: "long",
    });
    document.getElementById("local-date").textContent = todayLabel.charAt(0).toUpperCase() + todayLabel.slice(1);
    document.querySelector(".content-shell").scrollTop = 0;
    window.scrollTo(0, 0);
    document.querySelectorAll("[data-nav]").forEach(node => node.addEventListener("click", event => {
      event.preventDefault();
      const nav = node.dataset.nav;
      navigate(nav === "assistant" && document.body.dataset.view === "assistant" ? state.lastView : nav);
    }));
    document.getElementById("assistant-toggle").addEventListener("click", () => {
      if (document.body.dataset.view === "assistant") navigate(state.lastView);
      setAssistantCollapsed(true);
      document.getElementById("assistant-reopen").focus();
    });
    document.getElementById("assistant-reopen").addEventListener("click", () => {
      setAssistantCollapsed(false);
      document.getElementById("mensagem").focus();
    });
    window.addEventListener("popstate", () => navigate(viewFromHash(), false));
    document.querySelector("[data-refresh='beaches']").addEventListener("click", loadBeaches);
    document.querySelectorAll("[data-history-hours]").forEach(button => button.addEventListener("click", () => {
      state.historyHours = Number(button.dataset.historyHours);
      document.querySelectorAll("[data-history-hours]").forEach(item =>
        item.setAttribute("aria-pressed", String(Number(item.dataset.historyHours) === state.historyHours)));
      loadHistory();
    }));
    document.querySelectorAll("[data-food-filter]").forEach(button => button.addEventListener("click", () => {
      state.foodFilter = button.dataset.foodFilter;
      document.querySelectorAll("[data-food-filter]").forEach(b =>
        b.setAttribute("aria-pressed", String(b.dataset.foodFilter === state.foodFilter)));
      renderRestaurants();
    }));
    persistPicks();
    renderPlan();
    renderHome();
    startHomeSlideshow();
    try { setAssistantCollapsed(sessionStorage.getItem(assistantCollapsedKey) === "true"); }
    catch { setAssistantCollapsed(false); }
    navigate(viewFromHash(), false);
    loadBeaches();
    loadEvents();
    loadRestaurants();
  }

  return { start, navigate, setItinerary(itinerary) { state.itinerary = itinerary; renderPlan(); } };
})();
