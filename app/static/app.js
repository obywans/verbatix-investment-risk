"use strict";
const $app = document.getElementById("app");
let token = sessionStorage.getItem("token"), role = sessionStorage.getItem("role"), email = sessionStorage.getItem("email");
const charts = [];
const canWrite = () => role === "analyst" || role === "admin";

function el(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) e.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat()) if (c != null) e.append(c.nodeType ? c : document.createTextNode(String(c)));
  return e;
}
const fmt = (v, unit) => v == null ? "n/a" : (Math.abs(v) >= 1e6 ? v.toLocaleString("en", {maximumFractionDigits: 0}) : Number(v.toPrecision(4)).toLocaleString("en")) + (["%", "x", "days"].includes(unit) ? " " + unit : "");
function put(node, ...kids) { node.replaceChildren(...kids.flat().filter(k => k != null && k !== false)); }  // replaceChildren would print "null"
const tag = (txt, cls) => el("span", {class: "tag " + cls}, txt);

async function api(path, opts = {}) {
  const r = await fetch("/api" + path, {...opts, headers: {"Content-Type": "application/json", ...(token ? {Authorization: "Bearer " + token} : {}), ...(opts.headers || {})}});
  if (r.status === 401 && token) { logout(); throw new Error("Session expired"); }
  const text = await r.text();
  let body; try { body = JSON.parse(text); } catch { body = text; }
  if (!r.ok) throw new Error(typeof body === "object" && body.detail ? (Array.isArray(body.detail) ? body.detail.map(d => d.loc.slice(1).join(".") + ": " + d.msg).join("; ") : body.detail) : "HTTP " + r.status);
  return body;
}
const post = (p, b) => api(p, {method: "POST", body: b === undefined ? undefined : JSON.stringify(b)});

function logout() { sessionStorage.clear(); token = role = email = null; route(); }
function killCharts() { while (charts.length) charts.pop().destroy(); }
function chart(canvas, cfg) { const c = new Chart(canvas, {...cfg, options: {responsive: true, maintainAspectRatio: false, ...(cfg.options || {})}}); charts.push(c); return c; }
function chartBox() { const c = el("canvas"); return [el("div", {class: "chart"}, c), c]; }
function table(head, rows) {
  return el("table", {}, el("tr", {}, head.map(h => el("th", {}, h))), rows.map(r => el("tr", {}, r.map(c => c && c.nodeType ? el("td", {}, c) : el("td", {class: typeof c === "number" ? "n" : ""}, c == null ? "" : c)))));
}
function errBox() { return el("div", {class: "err"}); }
const guard = (box, fn) => async (ev) => { ev && ev.preventDefault && ev.preventDefault(); box.textContent = ""; try { await fn(ev); } catch (e) { box.textContent = e.message; } };

async function openReport(id, format) {
  const r = await fetch("/api/companies/" + id + "/report?format=" + format, {headers: {Authorization: "Bearer " + token}});
  if (!r.ok) { alert("Report failed: HTTP " + r.status); return; }
  const blob = new Blob([await r.text()], {type: format === "html" ? "text/html" : "text/plain"});
  window.open(URL.createObjectURL(blob), "_blank");
}

// ---------- login
function viewLogin() {
  const err = errBox();
  const f = el("form", {class: "row", onsubmit: guard(err, async () => {
    const r = await post("/auth/login", {email: f.email.value, password: f.password.value});
    token = r.access_token; role = r.role; email = f.email.value;
    sessionStorage.setItem("token", token); sessionStorage.setItem("role", role); sessionStorage.setItem("email", email);
    location.hash = "#/companies"; route();
  })}, el("label", {}, "Email", el("input", {name: "email", type: "email", required: true})), el("label", {}, "Password", el("input", {name: "password", type: "password", required: true})), el("button", {}, "Sign in"));
  put($app, el("section", {class: "card"}, el("h2", {}, "Sign in"), f, err));
}

// ---------- companies
async function viewCompanies() {
  const [cos] = await Promise.all([api("/companies")]);
  const err = errBox(), msg = el("div", {class: "muted"});
  const form = canWrite() ? el("form", {class: "row", onsubmit: guard(err, async () => {
    msg.textContent = "Downloading filings from filings.xbrl.org (can take 1-2 minutes)...";
    form.querySelector("button").disabled = true;
    try { const r = await post("/ingest/company", {lei: form.lei.value.trim(), max_filings: Number(form.n.value)}); msg.textContent = "Stored periods: " + (r.stored.join(", ") || "none new"); await viewCompanies(); }
    finally { form.querySelector("button").disabled = false; }
  })}, el("label", {}, "LEI", el("input", {name: "lei", placeholder: "549300EEJH4FEPDBBR25", minlength: 20, maxlength: 20, required: true, style: "width:230px"})),
     el("label", {}, "Filings", el("input", {name: "n", type: "number", value: 3, min: 1, max: 10})), el("button", {}, "Ingest company")) : null;
  const scores = await Promise.all(cos.map(c => api("/companies/" + c.id + "/analysis").catch(() => null)));
  put($app, el("h2", {}, "Companies"), form, msg, err, cos.length ? table(["Company", "LEI", "Country", "Latest period", "Score", "Rating", "Confidence"], cos.map((c, i) => {
    const a = scores[i];
    return [el("a", {class: "link", href: "#/company/" + c.id}, c.name), c.lei, c.country || "", a ? a.period_end : "", a ? fmt(a.score.score) : "", a ? el("span", {class: "rating " + a.score.rating}, a.score.rating) : "", a ? a.score.confidence : ""];
  })) : el("p", {class: "muted"}, "No companies yet. Ingest one by LEI."));
}

// ---------- company detail
async function viewCompany(id) {
  const [co, a, h, aiSt, scen, alerts] = await Promise.all([api("/companies/" + id), api("/companies/" + id + "/analysis"), api("/companies/" + id + "/history"), api("/ai/status"), api("/companies/" + id + "/scenarios"), api("/alerts?company_id=" + id)]);
  const sc = a.score;
  const root = el("div");
  root.append(el("h2", {}, co.name, " ", el("span", {class: "muted"}, co.lei + " | " + (co.country || "") + " | " + a.currency + " | period " + a.period_end)));
  const reports = el("p", {}, el("button", {class: "sec", onclick: () => openReport(id, "html")}, "Open HTML report"), " ", el("button", {class: "sec", onclick: () => openReport(id, "markdown")}, "Open Markdown report"));
  root.append(reports);

  // calculated block
  const calc = el("section", {class: "card calc"}, el("h3", {}, "Risk score", tag("Calculated", "calc")));
  calc.append(el("div", {}, el("span", {class: "big"}, fmt(sc.score)), " / 100  ", el("span", {class: "rating " + sc.rating}, sc.rating), el("span", {class: "muted"}, "   confidence " + sc.confidence + " (" + sc.confidence_label + ")")));
  calc.append(el("ul", {}, sc.explanation.map(t => el("li", {}, t))));
  if (a.warnings.length) calc.append(el("ul", {class: "err"}, a.warnings.map(t => el("li", {}, t))));
  calc.append(table(["Metric", "Component", "Value", "Good at", "Bad at", "Sub-score", "Weight", "Contribution"], sc.metrics.map(m => [m.key, m.component, m.value == null ? "undefined (" + m.extreme + ")" : fmt(m.value), m.good, m.bad, m.subscore, m.weight, m.contribution])));
  if (sc.missing.length) { calc.append(el("h3", {}, "Missing data (reduces confidence)")); calc.append(table(["Metric", "Weight", "Reason"], sc.missing.map(m => [m.key, m.weight, m.reason]))); }
  root.append(calc);

  // charts
  const [b1, c1] = chartBox(), [b2, c2] = chartBox();
  const sel = el("select", {}, Object.entries(h.ratios).filter(([, r]) => r.values.some(v => v != null)).map(([k, r]) => el("option", {value: k}, r.label + " (" + r.unit + ")")));
  sel.value = "current_ratio";
  const ratioChart = chart(c2, {type: "line", data: {labels: h.periods, datasets: [{label: "", data: [], borderColor: "#1c4a85", tension: .2}]}});
  const upd = () => { const r = h.ratios[sel.value]; ratioChart.data.datasets[0].label = r.label + " (" + r.unit + ")"; ratioChart.data.datasets[0].data = r.values; ratioChart.update(); };
  sel.addEventListener("change", upd); upd();
  chart(c1, {type: "line", data: {labels: h.periods, datasets: [{label: "Risk score (0 = low risk)", data: h.score, borderColor: "#b3261e", tension: .2}]}, options: {scales: {y: {min: 0, max: 100}}}});
  root.append(el("section", {class: "card calc"}, el("h3", {}, "History per filing", tag("Calculated", "calc")), el("div", {class: "grid"}, el("div", {}, b1), el("div", {}, sel, b2))));

  root.append(el("section", {class: "card calc"}, el("h3", {}, "Ratios", tag("Calculated", "calc")),
    table(["Ratio", "Value", "Formula", "Inputs", "Note"], Object.values(a.ratios).map(r => [r.label, r.value == null ? "n/a" : fmt(r.value, r.unit), r.formula, Object.entries(r.inputs || {}).map(([k, v]) => k + "=" + fmt(v)).join(", "), r.value == null ? r.reason : (r.note || "")]))));

  // scenario
  const sErr = errBox(), sOut = el("div");
  const sf = el("form", {class: "row", onsubmit: guard(sErr, async () => {
    const g = n => Number(sf[n].value);
    const r = await post("/companies/" + id + "/scenarios", {revenue_change_pct: g("rev"), cost_offset_share: g("off"), rate_shock_bp: g("bp"), floating_debt_share: g("flo"), fx_depreciation_pct: g("fx"), foreign_debt_share: g("fdebt"), foreign_revenue_share: g("frev"), tax_rate: g("tax")});
    renderScenario(sOut, r);
  })}, ...[["rev", "Revenue change %", -10], ["off", "Cost offset share 0-1", 0], ["bp", "Rate shock bp", 200], ["flo", "Floating debt share 0-1", 1], ["fx", "Currency depreciation %", 0], ["fdebt", "Foreign debt share", 0], ["frev", "Foreign revenue share", 0], ["tax", "Tax rate 0-1", 0]]
    .map(([n, l, v]) => el("label", {}, l, el("input", {name: n, type: "number", step: "any", value: v}))), canWrite() ? el("button", {}, "Run scenario") : el("span", {class: "muted"}, "read-only role"));
  root.append(el("section", {class: "card calc"}, el("h3", {}, "Scenario analysis (pro-forma on the latest filing)", tag("Calculated", "calc")), sf, sErr, sOut,
    scen.length ? el("p", {class: "muted"}, scen.length + " earlier scenario run(s) stored; latest: score " + scen[0].base_score + " to " + scen[0].stressed_score) : null));

  // AI
  const aiBox = el("div"), aiErr = errBox();
  const showAi = (s) => put(aiBox, el("p", {style: "white-space:pre-wrap"}, s.text), el("p", {class: "muted"}, s.provider + " / " + s.model + " / " + s.created_at + ". Generated text, not a calculation: verify against the calculated sections."));
  api("/companies/" + id + "/ai-summary").then(showAi).catch(() => put(aiBox, el("p", {class: "muted"}, "No AI interpretation stored.")));
  const aiBtn = el("button", {disabled: !aiSt.enabled || !canWrite(), onclick: guard(aiErr, async () => { aiBtn.disabled = true; try { showAi(await post("/companies/" + id + "/ai-summary")); } finally { aiBtn.disabled = false; } })}, "Generate interpretation");
  root.append(el("section", {class: "card ai"}, el("h3", {}, "AI interpretation (not a calculation)", tag("AI", "ai")),
    el("p", {class: "muted"}, aiSt.enabled ? "Provider: " + aiSt.provider + " (" + aiSt.model + ")." : "Disabled: " + aiSt.reason), aiBtn, aiErr, aiBox));

  root.append(el("section", {class: "card"}, el("h3", {}, "Alerts for this company"), alerts.length ? table(["Created", "Severity", "Status", "Message"], alerts.map(x => [x.created_at.slice(0, 16), x.severity, x.status, x.message])) : el("p", {class: "muted"}, "None.")));
  root.append(el("section", {class: "card"}, el("h3", {}, "Company settings"), canWrite() ? settingsForm(co) : el("p", {class: "muted"}, "Sector type: " + co.sector_type + ". Monitored: " + co.monitored)));
  put($app, root);
}

function settingsForm(co) {
  const err = errBox();
  const f = el("form", {class: "row", onsubmit: guard(err, async () => { await api("/companies/" + co.id, {method: "PATCH", body: JSON.stringify({sector_type: f.st.value, monitored: f.mon.checked})}); route(); })},
    el("label", {}, "Sector type (financial companies skip Altman Z')", el("select", {name: "st"}, ["non_financial", "financial"].map(v => el("option", {value: v, selected: v === co.sector_type}, v)))),
    el("label", {}, "Monitored", el("input", {name: "mon", type: "checkbox", checked: co.monitored, style: "width:auto"})), el("button", {}, "Save"));
  return el("div", {}, f, err);
}

function renderScenario(box, r) {
  const keys = ["current_ratio", "net_debt_to_ebitda", "debt_to_equity", "interest_coverage", "operating_margin", "equity_ratio", "altman_z"];
  const [cb, cv] = chartBox();
  put(box, el("p", {}, "Score ", el("b", {}, fmt(r.base.score)), " to ", el("b", {}, fmt(r.stressed.score)), " (delta ", fmt(r.score_delta), "), rating ", r.base.rating, " to ", r.stressed.rating, ", confidence ", r.stressed.confidence),
    r.applied.length ? el("ul", {}, r.applied.map(t => el("li", {}, t))) : null,
    r.not_computable.length ? el("ul", {class: "err"}, r.not_computable.map(t => el("li", {}, "Not computable: " + t))) : null,
    table(["Ratio", "Base", "Stressed", "Delta"], keys.map(k => [k, fmt(r.base.ratios[k]), fmt(r.stressed.ratios[k]), fmt(r.deltas[k])])),
    el("p", {class: "muted"}, r.assumptions.join(" ")), cb);
  chart(cv, {type: "bar", data: {labels: ["Risk score"], datasets: [{label: "Base", data: [r.base.score], backgroundColor: "#1f6f43"}, {label: "Stressed", data: [r.stressed.score], backgroundColor: "#b3261e"}]}, options: {indexAxis: "y", scales: {x: {min: 0, max: 100}}}});
}

// ---------- macro
async function viewMacro() {
  const series = await api("/macro/series");
  const err = errBox(), msg = el("div", {class: "muted"});
  const btn = canWrite() ? el("button", {onclick: guard(err, async () => { btn.disabled = true; msg.textContent = "Fetching ECB and World Bank series..."; try { const r = await post("/ingest/macro", {preset: true}); msg.textContent = r.series_ingested.length + " series, " + r.observations + " observations, " + r.failed.length + " failed."; await viewMacro(); } finally { btn.disabled = false; } })}, "Ingest preset series") : null;
  const sel = el("select", {}, series.map(s => el("option", {value: s.id}, s.source + ": " + s.name)));
  const [cb, cv] = chartBox(), info = el("p", {class: "muted"});
  const c = chart(cv, {type: "line", data: {labels: [], datasets: [{label: "", data: [], borderColor: "#1c4a85", pointRadius: 0}]}});
  const load = async () => {
    if (!sel.value) return;
    const r = await api("/macro/series/" + sel.value + "/observations?limit=240");
    c.data.labels = r.observations.map(o => o.period); c.data.datasets[0].data = r.observations.map(o => o.value); c.data.datasets[0].label = r.series.name + " (" + r.series.unit + ")"; c.update();
    info.textContent = "Source: " + r.series.source_url + " | retrieved " + r.series.last_retrieved_at;
  };
  sel.addEventListener("change", load);
  put($app, el("h2", {}, "Macro series"), btn, msg, err, series.length ? el("div", {}, sel, cb, info, table(["Source", "Series", "Unit", "Observations", "Latest period start"], series.map(s => [s.source, s.name, s.unit, s.observations, s.latest_period_start]))) : el("p", {class: "muted"}, "No series ingested yet."));
  await load();
}

// ---------- alerts
async function viewAlerts() {
  const [rules, alerts, evals, metrics, cos] = await Promise.all([api("/alert-rules"), api("/alerts"), api("/evaluations"), api("/alerts/metrics"), api("/companies")]);
  const err = errBox(), name = id => (cos.find(c => c.id === id) || {}).name || id;
  const evalBtn = canWrite() ? el("button", {onclick: guard(err, async () => { await post("/evaluations"); await viewAlerts(); })}, "Run evaluation now") : null;
  const rf = canWrite() ? el("form", {class: "row", onsubmit: guard(err, async () => {
    const kind = rf.kind.value, body = {name: rf.rname.value, metric: rf.metric.value, kind, operator: rf.op.value, threshold: Number(rf.thr.value), severity: rf.sev.value, company_id: rf.co.value ? Number(rf.co.value) : null};
    if (kind === "change") body.change_mode = rf.mode.value;
    if (rf.hook.value) body.webhook_url = rf.hook.value;
    await post("/alert-rules", body); await viewAlerts();
  })},
    el("label", {}, "Name", el("input", {name: "rname", required: true})),
    el("label", {}, "Company", el("select", {name: "co"}, el("option", {value: ""}, "all monitored"), cos.map(c => el("option", {value: c.id}, c.name)))),
    el("label", {}, "Metric", el("select", {name: "metric"}, metrics.map(m => el("option", {value: m}, m)))),
    el("label", {}, "Kind", el("select", {name: "kind"}, ["threshold", "change"].map(v => el("option", {value: v}, v)))),
    el("label", {}, "Operator (lt gt lte gte | up down any)", el("input", {name: "op", value: "gt", style: "width:90px"})),
    el("label", {}, "Threshold", el("input", {name: "thr", type: "number", step: "any", value: 50, required: true})),
    el("label", {}, "Change mode", el("select", {name: "mode"}, ["absolute", "percent"].map(v => el("option", {value: v}, v)))),
    el("label", {}, "Severity", el("select", {name: "sev"}, ["low", "medium", "high"].map(v => el("option", {value: v, selected: v === "medium"}, v)))),
    el("label", {}, "Webhook URL (admin only)", el("input", {name: "hook", placeholder: "https://...", style: "width:200px", disabled: role !== "admin"})), el("button", {}, "Create rule")) : null;
  const act = (a, st) => el("button", {class: "sec", onclick: guard(err, async () => { await api("/alerts/" + a.id, {method: "PATCH", body: JSON.stringify({status: st})}); await viewAlerts(); })}, st === "acknowledged" ? "Acknowledge" : "Close");
  put($app, el("h2", {}, "Alerts"), evalBtn, err,
    alerts.length ? table(["Created", "Company", "Severity", "Status", "Message", "Webhook", ""], alerts.map(a => [a.created_at.slice(0, 16), name(a.company_id), el("span", {class: "sev-" + a.severity}, a.severity), a.status, a.message, a.delivery_status + (a.delivery_attempts ? " (" + a.delivery_attempts + ")" : ""),
      canWrite() ? el("span", {}, a.status === "open" ? act(a, "acknowledged") : null, " ", a.status !== "closed" ? act(a, "closed") : null) : ""])) : el("p", {class: "muted"}, "No alerts."),
    el("h2", {}, "Rules"), rf, rules.length ? table(["Name", "Company", "Metric", "Rule", "Severity", "Active"], rules.map(r => [r.name, r.company_id ? name(r.company_id) : "all monitored", r.metric,
      r.kind === "threshold" ? r.operator + " " + r.threshold : "change " + r.operator + " " + r.threshold + " (" + r.change_mode + ")", r.severity, String(r.active)])) : el("p", {class: "muted"}, "No rules."),
    el("h2", {}, "Evaluation log"), evals.length ? table(["Started", "Trigger", "Companies", "Alerts opened", "Webhooks delivered", "Errors"], evals.map(e => [e.started_at.slice(0, 19), e.trigger, e.companies_evaluated, e.alerts_opened, e.webhooks_delivered, e.errors])) : el("p", {class: "muted"}, "No evaluation yet."));
}

// ---------- projects (cash-flow model)
async function viewProjects() {
  const list = await api("/projects");
  const err = errBox();
  const form = canWrite() ? el("form", {class: "row", onsubmit: guard(err, async () => {
    const file = form.csv.files[0];
    const p = await post("/projects", {name: form.pname.value, currency: form.cur.value, discount_rate: Number(form.rate.value) / 100});
    if (file) await api("/projects/" + p.id + "/lines/csv", {method: "POST", headers: {"Content-Type": "text/csv"}, body: await file.text()});
    location.hash = "#/project/" + p.id;
  })}, el("label", {}, "Project name", el("input", {name: "pname", required: true, maxlength: 200})), el("label", {}, "Currency", el("input", {name: "cur", value: "EUR", pattern: "[A-Za-z]{3}", required: true, style: "width:70px"})),
     el("label", {}, "Discount rate % (your input)", el("input", {name: "rate", type: "number", step: "any", min: 0, max: 100, value: 10, required: true})),
     el("label", {}, "Cash-flow CSV: period,category,label,amount", el("input", {name: "csv", type: "file", accept: ".csv,text/csv", style: "width:260px"})), el("button", {}, "Create project")) : null;
  put($app, el("h2", {}, "Projects"), el("p", {class: "muted"}, "Cash-flow model of one investment project. NPV, IRR and payback are calculated from the uploaded lines. Amounts are signed: inflow +, outflow -."), form, err,
    list.length ? table(["Project", "Currency", "Discount rate", "Lines", "Created"], list.map(p => [el("a", {class: "link", href: "#/project/" + p.id}, p.name), p.currency, (p.discount_rate * 100).toFixed(2) + " %", p.line_count, p.created_at.slice(0, 16)])) : el("p", {class: "muted"}, "No projects yet."));
}

async function viewProject(id) {
  const p = await api("/projects/" + id);
  const err = errBox(), out = el("div");
  const sl = (n, l) => el("label", {}, l, el("input", {name: n, type: "range", min: -50, max: 50, step: 5, value: 0, style: "width:180px"}), el("output", {name: n + "o"}, "0 %"));
  const f = el("form", {class: "row"}, sl("rev", "Revenue change"), sl("opx", "Operating cost change"), sl("cpx", "Capex change"),
    el("label", {}, "Discount rate % (blank = stored " + (p.discount_rate * 100).toFixed(2) + ")", el("input", {name: "rate", type: "number", step: "any", min: 0, max: 100})));
  const run = guard(err, async () => {
    for (const n of ["rev", "opx", "cpx"]) f[n + "o"].textContent = f[n].value + " %";
    const body = {revenue_pct: Number(f.rev.value), operating_cost_pct: Number(f.opx.value), capex_pct: Number(f.cpx.value)};
    if (f.rate.value !== "") body.discount_rate = Number(f.rate.value) / 100;
    renderProject(out, await post("/projects/" + id + "/evaluate", body));
  });
  f.addEventListener("input", run);
  const del = canWrite() ? el("button", {class: "sec", onclick: guard(err, async () => { if (confirm("Delete this project?")) { await api("/projects/" + id, {method: "DELETE"}); location.hash = "#/projects"; } })}, "Delete project") : null;
  put($app, el("h2", {}, p.name, " ", el("span", {class: "muted"}, p.currency + " | " + p.line_count + " lines | stored discount rate " + (p.discount_rate * 100).toFixed(2) + " %")), del,
    el("section", {class: "card calc"}, el("h3", {}, "Scenario", tag("Calculated", "calc")), f, err, out));
  await run();
}

function renderProject(box, r) {
  const b = r.base, s = r.scenario, yrs = v => v == null ? "not recovered" : v.toFixed(2) + " years", pct = v => v == null ? "n/a" : (v * 100).toFixed(2) + " %";
  const [cb, cv] = chartBox();
  put(box, table(["Result", "Base", "Scenario"], [["NPV (" + b.inputs.currency + ")", fmt(b.npv), fmt(s.npv)], ["IRR", pct(b.irr), pct(s.irr)], ["Payback", yrs(b.payback_years), yrs(s.payback_years)],
      ["Discount rate", pct(b.inputs.discount_rate), pct(s.inputs.discount_rate)], ["Outflow at t=0", fmt(b.total_outflow_t0), fmt(s.total_outflow_t0)]]),
    [b, s].map(x => x.irr_reason ? el("p", {class: "muted"}, x.irr_reason) : null).filter((x, i, a) => x && (i === 0 || x.textContent !== a[0].textContent)),
    cb, el("p", {class: "muted"}, "Calculated from the uploaded lines with the formulas in docs/METHODOLOGY.md. Calculated, not an AI interpretation. The discount rate is your input."));
  chart(cv, {type: "bar", data: {labels: b.flows.map(x => "t=" + x.period), datasets: [{label: "Base net cash flow", data: b.flows.map(x => x.net_cash_flow), backgroundColor: "#1f6f43"}, {label: "Scenario net cash flow", data: s.flows.map(x => x.net_cash_flow), backgroundColor: "#b3541e"}]}});
}

// ---------- router
async function route() {
  killCharts();
  const nav = document.getElementById("nav"), who = document.getElementById("who");
  if (!token) { nav.hidden = true; who.textContent = ""; return viewLogin(); }
  nav.hidden = false;
  put(who, email + " (" + role + ")", el("button", {class: "sec", onclick: logout}, "Sign out"));
  const [, tab, arg] = (location.hash || "#/companies").split("/");
  nav.querySelectorAll("a").forEach(a => a.classList.toggle("on", a.dataset.tab === (tab === "company" ? "companies" : tab === "project" ? "projects" : tab)));
  try {
    if (tab === "company") await viewCompany(arg); else if (tab === "macro") await viewMacro(); else if (tab === "alerts") await viewAlerts(); else if (tab === "projects") await viewProjects(); else if (tab === "project") await viewProject(arg); else await viewCompanies();
  } catch (e) { put($app, el("div", {class: "err"}, e.message)); }
}
window.addEventListener("hashchange", route);
route();
