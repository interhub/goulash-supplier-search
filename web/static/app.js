"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

const VERDICT = { first: "Звонить первым", backup: "Запасной вариант", weak: "Проверить вручную" };
const TYPE = { manufacturer: "Производитель", distributor: "Дистрибьютор", wholesaler: "Оптовая компания",
  retail: "Розничный магазин", directory: "Страница на площадке", other: "Тип не ясен" };
const REGION = { local: "В нужном регионе", delivers: "Возит в нужный регион", unknown: "Регион не указан",
  other_region: "Другой регион" };
const STATUS = { new: "Новый", contacted: "Написал", interested: "Интересен", rejected: "Отказ" };
const STATUS_ORDER = { interested: 0, contacted: 1, new: 2, rejected: 3 };
const FACTS = [["min_order", "Мин. заказ", "box"], ["price", "Цена", "tag"], ["delivery", "Доставка", "truck"], ["certificates", "Документы", "doc"]];

const state = { jobId: null, category: "", region: "", rows: [], notes: {}, view: "cards", sort: "score",
  status: "", filters: new Set(), pollTimer: null, clockTimer: null, startedAt: 0 };

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function icon(name, cls = "") {
  return `<svg class="icon ${cls}" aria-hidden="true"><use href="#i-${name}"/></svg>`;
}

function safeUrl(u) {
  return /^https?:\/\//i.test(u || "") ? u : "#";
}

function siteLabel(u) {
  try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return u; }
}

function plural(n, one, few, many) {
  const m10 = n % 10, m100 = n % 100;
  if (m10 === 1 && m100 !== 11) return one;
  if (m10 >= 2 && m10 <= 4 && (m100 < 10 || m100 >= 20)) return few;
  return many;
}

async function api(path, opts = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  let data = null;
  try { data = await res.json(); } catch { /* empty body */ }
  if (!res.ok) {
    const detail = data && data.detail;
    throw new Error(typeof detail === "string" ? detail : detail ? "Проверьте поля формы." : "Сервер не ответил. Попробуйте ещё раз.");
  }
  return data;
}

/* Limits and history */

async function loadStatus() {
  try {
    const s = await api("/api/status");
    const left = Math.max(0, s.runs_limit - s.runs_used);
    const pill = $("[data-runs-left]");
    pill.textContent = `${left} из ${s.runs_limit} новых поисков`;
    pill.hidden = false;
  } catch { /* the counter is optional */ }
}

async function loadHistory() {
  try {
    const items = await api("/api/history");
    $("#history-block").hidden = !items.length;
    $("#history").innerHTML = items.map((h) => `
      <li><a href="?job=${esc(h.id)}" data-job="${esc(h.id)}">
        <span class="h-title">${esc(h.category)}</span>
        <span class="h-meta">
          <span>${icon("pin")}${esc(h.region)}</span>
          <span>${h.count} ${plural(h.count, "поставщик", "поставщика", "поставщиков")}</span>
          <span>${h.first} звонить первыми</span>
        </span>
        <span class="h-arrow">${icon("arrow")}</span>
      </a></li>`).join("");
  } catch { /* history is optional */ }
}

/* Search and progress */

function showError(msg) {
  const el = $("#form-error");
  el.textContent = msg;
  el.hidden = !msg;
}

async function submitSearch(ev) {
  ev.preventDefault();
  const category = $("#category").value.trim();
  const region = $("#region").value.trim();
  if (category.length < 2 || region.length < 2) {
    showError("Напишите, что ищете, и город или регион.");
    return;
  }
  showError("");
  $("#search-btn").disabled = true;
  try {
    const { job_id } = await api("/api/search", { method: "POST", body: JSON.stringify({ category, region }) });
    openJob(job_id, true);
  } catch (err) {
    showError(err.message);
  } finally {
    $("#search-btn").disabled = false;
  }
}

function setStages(log) {
  const text = log.join("\n");
  const reached = { search: true, fetch: text.includes("скачиваю сайты"), read: text.includes("читаю сайты"), done: false };
  const order = ["search", "fetch", "read", "done"];
  order.forEach((key, i) => {
    const li = $(`[data-stage="${key}"]`);
    const next = order[i + 1];
    const isDone = next && reached[next];
    li.classList.toggle("is-done", !!isDone);
    li.classList.toggle("is-active", !isDone && reached[key]);
  });
}

function startClock(createdSec) {
  state.startedAt = Math.min(Date.now(), createdSec * 1000);
  clearInterval(state.clockTimer);
  const tick = () => {
    const s = Math.floor((Date.now() - state.startedAt) / 1000);
    $("#timer").textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  };
  tick();
  state.clockTimer = setInterval(tick, 1000);
}

function openJob(jobId, scroll) {
  state.jobId = jobId;
  history.replaceState(null, "", `?job=${jobId}`);
  clearTimeout(state.pollTimer);
  $("#results").hidden = true;
  poll(scroll, true);
}

async function poll(scroll, first) {
  let job;
  try {
    job = await api(`/api/jobs/${state.jobId}`);
  } catch (err) {
    showError(err.message);
    $("#progress").hidden = true;
    return;
  }
  state.category = job.category;
  state.region = job.region;
  $("#category").value = job.category;
  $("#region").value = job.region;

  if (job.state === "done") {
    clearInterval(state.clockTimer);
    $("#progress").hidden = true;
    state.rows = job.rows;
    state.notes = job.notes || {};
    renderResults();
    $("#results").hidden = false;
    if (scroll) $("#results").scrollIntoView({ behavior: "smooth", block: "start" });
    loadStatus();
    loadHistory();
    return;
  }

  const box = $("#progress");
  box.hidden = false;
  const panel = $(".progress", box);
  panel.classList.toggle("is-error", job.state === "error");
  $("#log").textContent = job.log.join("\n");
  if (job.state === "error") {
    clearInterval(state.clockTimer);
    $("#progress-title").textContent = job.error || "Поиск не удался";
    $(".skeletons", box).hidden = true;
    return;
  }
  $(".skeletons", box).hidden = false;
  if (first) {
    startClock(job.created);
    if (scroll) box.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  $("#progress-title").textContent = `Ищу: ${job.category}, ${job.region}`;
  setStages(job.log);
  state.pollTimer = setTimeout(() => poll(scroll, false), 2000);
}

/* Results */

function noteOf(id) {
  return state.notes[id] || { status: "new", note: "" };
}

function visibleRows() {
  const rows = state.rows.filter((r) => {
    for (const f of state.filters) {
      if (f === "region" && !["local", "delivers"].includes(r.region_fit)) return false;
      if (f === "phone" && !r.phones.length) return false;
      if (["price", "min_order", "certificates"].includes(f) && !r.facts[f]) return false;
    }
    return !state.status || noteOf(r.id).status === state.status;
  });
  const byScore = (a, b) => b.score - a.score;
  const sorters = {
    score: byScore,
    name: (a, b) => a.name.localeCompare(b.name, "ru"),
    status: (a, b) => (STATUS_ORDER[noteOf(a.id).status] - STATUS_ORDER[noteOf(b.id).status]) || byScore(a, b),
  };
  return [...rows].sort(sorters[state.sort]);
}

function renderResults() {
  const rows = state.rows;
  const first = rows.filter((r) => r.verdict === "first").length;
  $("#results-title").textContent = `${state.category}, ${state.region}`;
  $("#results-sub").textContent = rows.length
    ? `${rows.length} ${plural(rows.length, "поставщик", "поставщика", "поставщиков")}, звонить первыми: ${first}. Каждый контакт и факт сверен с текстом сайта, у каждого есть цитата и ссылка на страницу.`
    : "Поставщиков не нашлось. Попробуйте назвать товар иначе или взять регион шире.";
  $("#export-xlsx").href = `/api/jobs/${state.jobId}/export.xlsx`;
  $("#export-csv").href = `/api/jobs/${state.jobId}/export.csv`;
  renderView();
}

function renderView() {
  const rows = visibleRows();
  const ranks = new Map([...state.rows].sort((a, b) => b.score - a.score).map((r, i) => [r.id, i + 1]));
  const nothing = !state.rows.length;
  $("#empty").hidden = rows.length > 0 && !nothing;
  $("#empty-text").textContent = nothing ? "По этому запросу поставщиков не нашлось."
    : "Под эти фильтры никто не подходит. Снимите часть фильтров.";
  $("#cards").hidden = state.view !== "cards";
  $("#table-wrap").hidden = state.view !== "table";
  if (state.view === "cards") $("#cards").innerHTML = rows.map((r) => cardHtml(r, ranks.get(r.id))).join("");
  else $("#table-wrap").innerHTML = rows.length ? tableHtml(rows, ranks) : "";
}

function telHref(v) {
  return `tel:${v.replace(/[^\d+]/g, "")}`;
}

function actionsHtml(r) {
  if (!r.site_ok) {
    return `<div class="site-error">${icon("alert")}<span>Данные с сайта не получены: ${esc(r.site_error)}. Контакты и условия посмотрите на сайте вручную.</span></div>
      <div class="actions"><a class="act" href="${esc(safeUrl(r.url))}" target="_blank" rel="noopener nofollow">${icon("globe")}${esc(siteLabel(r.url))}${icon("external")}</a></div>`;
  }
  const verified = icon("check", "ok");
  const phones = r.phones.map((p) => `<a class="act" href="${esc(telHref(p.value))}" title="Найден на ${esc(p.url)}">${icon("phone")}${esc(p.value)}${verified}</a>`);
  const emails = r.emails.map((e) => `<a class="act" href="mailto:${esc(e.value)}" title="Найдена на ${esc(e.url)}">${icon("mail")}${esc(e.value)}${verified}</a>`);
  const none = [];
  if (!phones.length) none.push("телефона");
  if (!emails.length) none.push("почты");
  return `<div class="actions">${phones.join("")}${emails.join("")}</div>${none.length ? `<p class="muted">На сайте нет ${none.join(" и ")}.</p>` : ""}`;
}

function factHtml(r, [key, label, ic]) {
  const f = r.facts[key];
  const value = f ? esc(f.value) : (r.site_ok ? "Нет на сайте" : "Не проверено");
  return `<div class="fact${f ? "" : " is-empty"}"><span class="label">${icon(ic)}${label}</span><span class="value" ${f ? `title="${esc(f.value)}"` : ""}>${value}</span></div>`;
}

function evidenceHtml(r) {
  const items = [];
  for (const [key, label] of FACTS) {
    const f = r.facts[key];
    if (f) items.push(`<div class="ev"><span class="ev-label">${label}</span><q>${esc(f.quote)}</q>
      <a href="${esc(safeUrl(f.url))}" target="_blank" rel="noopener nofollow">${esc(siteLabel(f.url))}${icon("external")}</a></div>`);
  }
  const where = r.regions && r.city && r.regions.includes(r.city) ? r.regions : [r.city, r.regions].filter(Boolean).join(". ");
  items.push(`<div class="ev"><span class="ev-label">Регион: ${esc(REGION[r.region_fit] || "")}</span>${where ? `<span>${esc(where)}</span>` : ""}${r.region_quote ? `<q>${esc(r.region_quote)}</q>` : ""}</div>`);
  if (r.products) items.push(`<div class="ev"><span class="ev-label">Что поставляет</span><span>${esc(r.products)}</span></div>`);
  items.push(`<div class="ev"><span class="ev-label">Почему попал в поиск</span><span>${esc(r.found_reason)}</span></div>`);
  return items.join("");
}

function cardHtml(r, rank) {
  const n = noteOf(r.id);
  const reasons = r.reasons.map((x) => `<li class="${x.ok ? "plus" : "minus"}"><span class="pts">${x.ok ? "+" + x.points : "0"}</span><span>${esc(x.text)}</span></li>`).join("");
  const statusBtns = Object.entries(STATUS).map(([k, v]) => `<button type="button" data-status="${k}" aria-pressed="${n.status === k}">${v}</button>`).join("");
  const site = r.site_ok ? `<a href="${esc(safeUrl(r.site))}" target="_blank" rel="noopener nofollow">${icon("globe")}${esc(siteLabel(r.site))}</a>` : "";
  const meta = [TYPE[r.supplier_type], r.city].filter(Boolean).map((x) => `<span>${esc(x)}</span>`).join("");
  return `
  <article class="panel supplier${n.status === "rejected" ? " is-rejected" : ""}" data-id="${esc(r.id)}">
    <div class="s-head">
      <span class="score-badge ${r.verdict}" title="Оценка из 100">${r.score}</span>
      <div>
        <div class="s-name"><span class="s-rank">#${rank}</span><h3>${esc(r.name)}</h3></div>
        <div class="s-meta">${meta}${site}</div>
      </div>
      <span class="verdict ${r.verdict}">${VERDICT[r.verdict]}</span>
    </div>
    ${r.summary ? `<p class="s-summary">${esc(r.summary)}</p>` : ""}
    ${actionsHtml(r)}
    ${r.site_ok ? `<div class="facts">${FACTS.map((f) => factHtml(r, f)).join("")}</div>` : ""}
    <details class="details">
      <summary>Цитаты с сайта и расчёт оценки ${r.score} из 100${icon("chevron")}</summary>
      <div class="details-body">
        <div class="evidence">${evidenceHtml(r)}</div>
        <div><p class="why-head">Баллы</p><ul class="why">${reasons}</ul></div>
      </div>
    </details>
    <div class="s-foot">
      <div class="status-seg" role="group" aria-label="Статус">${statusBtns}</div>
      <input class="note-input" type="text" maxlength="2000" placeholder="Заметка: о чём договорились, что уточнить" aria-label="Заметка" value="${esc(n.note)}">
      <button type="button" class="btn btn-secondary btn-sm" data-letter aria-expanded="false">${icon("send")}Черновик письма</button>
      <span class="saved" hidden>${icon("check")}Сохранено</span>
    </div>
    <div class="letter" hidden></div>
  </article>`;
}

function factCell(r, key) {
  const f = r.facts[key];
  return f ? `<td class="wide">${esc(f.value)}</td>` : `<td class="dim">${r.site_ok ? "нет на сайте" : "не проверено"}</td>`;
}

function tableHtml(rows, ranks) {
  const head = `<thead><tr>
    <th data-sort="score" class="num">Оценка</th><th data-sort="name">Поставщик</th><th>Решение</th><th>Регион</th>
    <th>Телефон</th><th>Почта</th><th>Мин. заказ</th><th>Цена</th><th>Доставка</th><th>Документы</th><th data-sort="status">Статус</th>
  </tr></thead>`;
  const body = rows.map((r) => {
    const n = noteOf(r.id);
    return `<tr>
    <td class="num"><span class="score-badge ${r.verdict}">${r.score}</span></td>
    <td class="wide t-name"><b>${ranks.get(r.id)}. ${esc(r.name)}</b><a href="${esc(safeUrl(r.site))}" target="_blank" rel="noopener nofollow">${esc(siteLabel(r.site))}</a></td>
    <td><span class="verdict ${r.verdict}">${VERDICT[r.verdict]}</span></td>
    <td>${esc(REGION[r.region_fit] || "")}${r.city ? `<br><span class="dim">${esc(r.city)}</span>` : ""}</td>
    <td class="mono">${r.phones.map((p) => `<a href="${esc(telHref(p.value))}">${esc(p.value)}</a>`).join("<br>") || "<span class=dim>-</span>"}</td>
    <td>${r.emails.map((e) => `<a href="mailto:${esc(e.value)}">${esc(e.value)}</a>`).join("<br>") || "<span class=dim>-</span>"}</td>
    ${factCell(r, "min_order")}${factCell(r, "price")}${factCell(r, "delivery")}${factCell(r, "certificates")}
    <td>${STATUS[n.status]}${n.note ? `<br><span class="dim">${esc(n.note)}</span>` : ""}</td>
  </tr>`;
  }).join("");
  return `<table class="grid-table">${head}<tbody>${body}</tbody></table>`;
}

/* Notes and statuses */

async function saveNote(card, patch) {
  const id = card.dataset.id;
  const entry = { ...noteOf(id), ...patch };
  state.notes[id] = entry;
  try {
    state.notes[id] = await api(`/api/notes/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify({ status: entry.status, note: entry.note }) });
    const saved = $(".saved", card);
    saved.hidden = false;
    clearTimeout(saved._t);
    saved._t = setTimeout(() => { saved.hidden = true; }, 1600);
  } catch (err) {
    alert(err.message);
  }
}

function onCardsClick(ev) {
  const card = ev.target.closest(".supplier");
  if (!card) return;
  const statusBtn = ev.target.closest("[data-status]");
  if (statusBtn) {
    const status = statusBtn.dataset.status;
    $$("[data-status]", card).forEach((b) => b.setAttribute("aria-pressed", String(b === statusBtn)));
    card.classList.toggle("is-rejected", status === "rejected");
    saveNote(card, { status, note: $(".note-input", card).value });
    return;
  }
  if (ev.target.closest("[data-letter]")) toggleLetter(card);
  if (ev.target.closest("[data-copy]")) copyLetter(card);
}

function onCardsChange(ev) {
  if (!ev.target.classList.contains("note-input")) return;
  const card = ev.target.closest(".supplier");
  if (ev.target.value.trim() !== (noteOf(card.dataset.id).note || "")) saveNote(card, { note: ev.target.value });
}

/* First letter to a supplier */

function letterText(r) {
  const cat = state.category.toLowerCase();
  const f = r.facts;
  const asks = [
    f.price ? `Подтвердите, пожалуйста, актуальную цену для ресторанов: на сайте указано «${f.price.value}». Есть ли отдельный прайс для HoReCa?` : `Пришлите, пожалуйста, прайс для ресторанов на ${cat} и варианты фасовки.`,
    f.min_order ? `Минимальный заказ на сайте: «${f.min_order.value}». Действует ли он для доставки к нам (${state.region})?` : "Какой минимальный объём заказа?",
    f.delivery ? `По доставке на сайте: «${f.delivery.value}». Какие дни и время доставки к нам (${state.region})?` : `Как и в какие дни вы доставляете к нам (${state.region})? Сколько стоит доставка?`,
    f.certificates ? `Какие документы идут с каждой поставкой? На сайте упомянуто: «${f.certificates.value}».` : "Какие документы идут с поставкой: декларации, ветеринарные документы, оформление в Меркурии?",
    "Можно ли получить образцы или пробную партию?",
  ];
  return `Тема: Запрос условий поставки: ${state.category}, ${state.region}

Здравствуйте!

Меня зовут [имя], я отвечаю за закупки в [название ресторана или сети] (${state.region}). Нашли вашу компанию на сайте ${siteLabel(r.site)}, интересует ${cat}.

${asks.map((a, i) => `${i + 1}. ${a}`).join("\n")}

Ориентировочный объём: [__ кг или штук в неделю].

Спасибо! Буду ждать ответа.
[имя, должность, телефон]`;
}

function toggleLetter(card) {
  const box = $(".letter", card);
  const btn = $("[data-letter]", card);
  const opening = box.hidden;
  if (opening && !box.innerHTML) {
    const r = state.rows.find((x) => x.id === card.dataset.id);
    const text = letterText(r);
    const [subjectLine, ...rest] = text.split("\n");
    const subject = subjectLine.replace(/^Тема: /, "");
    const to = r.emails[0] ? r.emails[0].value : "";
    const mail = `mailto:${encodeURIComponent(to)}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(rest.join("\n").trim())}`;
    box.innerHTML = `<p class="muted">Подставьте своё имя и объём. Вопросы, на которые сайт уже ответил, превращены в уточнения.</p>
      <textarea aria-label="Текст письма">${esc(text)}</textarea>
      <div class="letter-actions">
        <button type="button" class="btn btn-primary btn-sm" data-copy>${icon("copy")}<span>Скопировать</span></button>
        ${to ? `<a class="btn btn-secondary btn-sm" href="${esc(mail)}">${icon("mail")}Открыть в почте</a>` : ""}
      </div>`;
  }
  box.hidden = !opening;
  btn.setAttribute("aria-expanded", String(opening));
  btn.lastChild.textContent = opening ? "Скрыть письмо" : "Черновик письма";
  if (opening) $("textarea", box).focus({ preventScroll: true });
}

async function copyLetter(card) {
  const area = $(".letter textarea", card);
  const label = $("[data-copy] span", card);
  try {
    await navigator.clipboard.writeText(area.value);
  } catch {
    area.select();
    document.execCommand("copy");
  }
  label.textContent = "Скопировано";
  setTimeout(() => { label.textContent = "Скопировать"; }, 1500);
}

/* Wiring */

function init() {
  $("#search-form").addEventListener("submit", submitSearch);
  $$("[data-example]").forEach((b) => b.addEventListener("click", () => {
    const [c, r] = b.dataset.example.split("|");
    $("#category").value = c;
    $("#region").value = r;
    $("#search-form").requestSubmit();
  }));
  $$(".seg [data-view]").forEach((b) => b.addEventListener("click", () => {
    state.view = b.dataset.view;
    $$(".seg [data-view]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    renderView();
  }));
  $$("[data-filter]").forEach((b) => b.addEventListener("click", () => {
    const on = b.getAttribute("aria-pressed") !== "true";
    b.setAttribute("aria-pressed", String(on));
    on ? state.filters.add(b.dataset.filter) : state.filters.delete(b.dataset.filter);
    renderView();
  }));
  $("#sort").addEventListener("change", (e) => { state.sort = e.target.value; renderView(); });
  $("#status-filter").addEventListener("change", (e) => { state.status = e.target.value; renderView(); });
  $("#table-wrap").addEventListener("click", (e) => {
    const th = e.target.closest("th[data-sort]");
    if (!th) return;
    state.sort = th.dataset.sort;
    $("#sort").value = state.sort;
    renderView();
  });
  $("#cards").addEventListener("click", onCardsClick);
  $("#cards").addEventListener("change", onCardsChange);
  $("#cards").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && e.target.classList.contains("note-input")) e.target.blur();
  });
  $("#history").addEventListener("click", (e) => {
    const a = e.target.closest("[data-job]");
    if (!a) return;
    e.preventDefault();
    openJob(a.dataset.job, true);
  });

  loadStatus();
  loadHistory();
  const job = new URLSearchParams(location.search).get("job");
  if (job && /^[a-f0-9]{32}$/.test(job)) openJob(job, true);
}

init();
