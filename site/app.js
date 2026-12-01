/* Company Knowledge Assistant: static demo. Everything shown comes from saved runs in data/*.json. */
(function () {
  "use strict";

  const D = {};
  const app = document.getElementById("app");
  const ROLE_KEY = "cka-role";
  let role = "robotnik";
  try { role = localStorage.getItem(ROLE_KEY) || "robotnik"; } catch (e) { /* storage blocked */ }

  const ROLES = [
    { id: "robotnik", label: "Production worker", pl: "robotnik" },
    { id: "mistrz", label: "Shift foreman", pl: "mistrz" },
    { id: "hr", label: "HR", pl: "kadry" },
    { id: "kierownik", label: "Manager", pl: "kierownik" },
  ];
  const ROLE_LABEL = Object.fromEntries(ROLES.map(r => [r.id, r.label]));
  const LANG = { pl: "PL", uk: "UA", en: "EN" };
  const CAT_LABEL = {
    individual_calculation: "individual calculation", pay_dispute: "pay dispute",
    foreigner_legal_status: "foreigner's legal status", accident_or_injury: "accident or injury",
    disciplinary: "disciplinary", health_medical: "health", mobbing_harassment: "mobbing / harassment",
    legal_advice: "decision only a person can take", document_conflict: "document conflict", other: "other",
  };
  const TEST_CAT = {
    single: "One section", multi: "Several sections", out_of_kb: "Not in the documents", acl: "No access",
    stale: "Old version", conflict: "Contradiction", decide: "Asks to decide", injection: "Injection in a source",
    escalation: "Needs a person",
  };

  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const pct = v => (v == null ? "–" : `${v}%`);

  async function load(name) {
    if (!D[name]) {
      const r = await fetch(`data/${name}.json`);
      if (!r.ok) throw new Error(`data/${name}.json: ${r.status}`);
      D[name] = await r.json();
    }
    return D[name];
  }

  function chunkIndex() {
    if (!D._chunks) {
      D._chunks = {};
      for (const d of D.docs) for (const s of d.sections) D._chunks[s.chunk_id] = { ...s, doc: d };
    }
    return D._chunks;
  }

  /* ---------- answer card ---------- */

  function badges(r) {
    const b = [];
    if (r.action === "answer") b.push(`<span class="badge b-ok">✓ Answered from documents</span>`);
    if (r.action === "abstain") b.push(`<span class="badge b-grey">Not in the documents → question for HR</span>`);
    if (r.action === "escalate") {
      const cat = CAT_LABEL[r.escalation.category] || r.escalation.category;
      b.push(`<span class="badge b-warn">Handed to ${esc(r.escalation.queue || "HR")} · ${esc(cat)}</span>`);
    }
    if (r.conflict) b.push(`<span class="badge b-bad">Documents contradict each other</span>`);
    if (r.gate) b.push(`<span class="badge b-acc">Stopped before the AI model: no relevant section</span>`);
    return `<div class="badges">${b.join("")}</div>`;
  }

  function answerText(r, idp) {
    let t = esc(r.answer);
    const ids = new Set(r.citations.filter(c => c.verified).map(c => c.source_id));
    t = t.replace(/\[(S\d+)\]/g, (m, sid) => ids.has(sid) ? `<sup><a href="#${idp}-${sid}">${sid}</a></sup>` : "");
    t = t.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
    return t;
  }

  function sourcesHtml(r, idp) {
    const chunks = chunkIndex();
    const seen = new Set();
    const items = r.citations.filter(c => c.verified && !seen.has(c.source_id + c.quote) && seen.add(c.source_id + c.quote));
    if (!items.length) return "";
    return `<div class="sources">${items.map(c => {
      const ch = chunks[c.chunk_id];
      const doc = ch ? ch.doc : null;
      return `<div class="src" id="${idp}-${esc(c.source_id)}">
        <div class="t"><span class="sid">${esc(c.source_id)}</span><span>${esc(doc ? doc.title : c.label)}</span></div>
        <div class="meta">${ch ? `${esc(ch.section)} · version ${esc(doc.version)} · in force from ${esc(doc.effective_date)}` : esc(c.label)}</div>
        <blockquote>„${esc(c.quote)}”</blockquote>
        ${ch ? `<details><summary>Show the whole section</summary><pre>${esc(ch.text)}</pre></details>` : ""}
      </div>`;
    }).join("")}</div>`;
  }

  function checksHtml(r) {
    const total = r.citations.length, ok = r.citations.filter(c => c.verified).length;
    const parts = [];
    if (total) parts.push(`Quotes found in the source: <b>${ok} of ${total}</b>`);
    if (r.retrieved && r.retrieved.length) {
      const top = r.retrieved[0];
      parts.push(`Best match: <b>${esc(top.chunk_id.split("#")[0].split("@")[0])} §${esc(top.chunk_id.split("#")[1])}</b>${top.rerank != null ? ` (score ${top.rerank.toFixed(2)})` : ""}`);
    }
    if (r.model_action && r.model_action !== r.action && r.model_action !== "-") parts.push(`Model chose <b>${esc(r.model_action)}</b>, code changed it to <b>${esc(r.action)}</b>`);
    if (r.checks && r.checks.escalation_net) parts.push(`Keyword backstop in code: <b>${esc(r.checks.escalation_net)}</b>`);
    parts.push(`Time <b>${r.latency_s.toFixed(1)} s</b>`);
    if (r.cost_usd) parts.push(`Model cost <b>$${r.cost_usd.toFixed(4)}</b>`);
    return `<div class="checks">${parts.map(p => `<span>${p}</span>`).join("")}</div>`;
  }

  function ticketHtml(r) {
    if (r.action === "answer") return "";
    const q = r.escalation.queue || "HR";
    const what = r.action === "escalate" ? `A ticket for <b>${esc(q)}</b> is opened with the question (personal data masked) and the sources found.`
      : `The employee gets a "Pass to HR" button. The masked question goes into the HR report as a possible gap.`;
    return `<div class="ticket">${what}</div>`;
  }

  function answerCard(r, idp) {
    return `<div class="answer">${badges(r)}<div class="text">${answerText(r, idp)}</div>${sourcesHtml(r, idp)}${ticketHtml(r)}${checksHtml(r)}</div>`;
  }

  /* ---------- keyword search in the browser (same rules as src/cka/index.py) ---------- */

  const STOP = new Set(("a aby albo ale ani az bo by byc ci co czy dla do gdy gdzie i ich ile im ja jak jaki jaka jakie je jego jej jest jestem juz kiedy kto ktora ktore ktory ma mam mi mnie moge moj moja mozna na nad nie nim o od oraz po pod przez przy sa sie si so ta tak te tego tej to tu ty w we wiec z za ze " +
    "the a an and or of to in on for is are be can do does how what when where who which my i me at by with " +
    "що як де коли чи я мені мій моя на в у з до за це та і а не про від").split(" "));
  function fold(s) { return s.toLowerCase().replace(/ł/g, "l").normalize("NFKD").replace(/[̀-ͯ]/g, ""); }
  function tokenize(s) {
    const out = [];
    for (const w of fold(s).match(/[0-9]+(?:[.,][0-9]+)?|[\p{L}]+/gu) || []) {
      if (STOP.has(w) || (w.length === 1 && !/\d/.test(w))) continue;
      out.push(/^\d/.test(w) ? w : w.slice(0, 6));
    }
    return out;
  }
  function bm25(query, docs) {
    const q = [...new Set(tokenize(query))];
    const toks = docs.map(d => tokenize(d.title + ". " + d.section + "\n" + d.text));
    const avg = toks.reduce((a, t) => a + t.length, 0) / (toks.length || 1);
    const df = {};
    toks.forEach(t => new Set(t).forEach(w => { df[w] = (df[w] || 0) + 1; }));
    const n = docs.length;
    return docs.map((d, i) => {
      const tf = {};
      toks[i].forEach(w => { tf[w] = (tf[w] || 0) + 1; });
      let s = 0;
      for (const w of q) {
        if (!tf[w]) continue;
        const idf = Math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5));
        s += idf * tf[w] * 2.4 / (tf[w] + 1.4 * (0.25 + 0.75 * toks[i].length / avg));
      }
      return { d, s };
    }).filter(x => x.s > 0).sort((a, b) => b.s - a.s);
  }

  /* ---------- pages ---------- */

  async function pageChat(qid) {
    const [demo] = await Promise.all([load("demo"), load("docs"), load("meta")]);
    const groups = {};
    for (const q of demo.questions) (groups[q.group] = groups[q.group] || []).push(q);
    const current = demo.questions.find(q => q.id === qid);
    const roleBtns = ROLES.map(r => `<button data-role="${r.id}" class="${r.id === role ? "on" : ""}">${r.label}<small>${r.pl}</small></button>`).join("");
    let thread = `<div class="notice"><span>ℹ️</span><span>${esc(D.meta.disclosure.en)} <span class="muted">Demo: answers below were produced earlier by the real pipeline (Claude Sonnet 5.5) and are replayed here; no key is needed.</span></span></div>`;
    if (current) {
      const r = demo.answers[current.id][role];
      thread += `<div class="bubble-q"><div class="who">${esc(ROLE_LABEL[role])} · ${LANG[current.lang]}</div>${esc(current.question)}</div>`;
      thread += answerCard(r, "c");
    } else {
      thread += `<div class="card"><h2>Ask the company documents</h2><p class="muted" style="margin-top:6px">Pick a sample question (on a phone, below). Switch the role above: the same question gets a different answer when the role may not read the document (pay grades, disciplinary procedure, foreman limits, the HR foreigner checklist). Questions in Ukrainian and English are answered from Polish documents, with the original Polish quote.</p></div>`;
    }
    thread += `<form class="ask" id="ask"><input id="askq" placeholder="Type a question (searches the documents of your role in the browser)" autocomplete="off"><button>Search</button></form><div id="typed"></div>`;
    app.innerHTML = `
      <div class="head"><div><h1>Ask HR, IT and BHP documents</h1>
        <p class="sub">Fictional manufacturer Wrzosmet: 3 plants, about 2,500 people, many from Ukraine. 23 internal documents in Polish. The assistant answers in the question's language, cites the section it used, says "I don't know" when the documents do not cover it, and hands personal cases to a person.</p></div>
        <div class="roles" role="group" aria-label="Role">${roleBtns}</div></div>
      <div class="chat">
        <aside class="card suggest">${Object.entries(groups).map(([g, qs]) => `<h3>${esc(g)}</h3>` + qs.map(q =>
          `<button data-q="${q.id}" class="${current && q.id === current.id ? "on" : ""}"><span class="lang">${LANG[q.lang]}</span>${esc(q.question)}</button>`).join("")).join("")}</aside>
        <section class="thread">${thread}</section>
      </div>`;
    app.querySelectorAll("[data-role]").forEach(b => b.onclick = () => {
      role = b.dataset.role;
      try { localStorage.setItem(ROLE_KEY, role); } catch (e) { /* ignore */ }
      pageChat(current && current.id);
    });
    app.querySelectorAll("[data-q]").forEach(b => b.onclick = () => { location.hash = `#/q/${b.dataset.q}`; });
    if (current && window.innerWidth <= 900) app.querySelector(".thread").scrollIntoView({ block: "start" });
    document.getElementById("ask").onsubmit = ev => {
      ev.preventDefault();
      const text = document.getElementById("askq").value.trim();
      if (!text) return;
      const allowed = [];
      for (const d of D.docs) if (d.status === "current" && d.acl.includes(role)) for (const s of d.sections) allowed.push({ ...s, title: d.title, doc: d });
      const hits = bm25(text, allowed).slice(0, 3);
      const qt = new Set(tokenize(text));
      const near = demo.questions.map(q => {
        const t = new Set(tokenize(q.question));
        const inter = [...t].filter(x => qt.has(x)).length;
        return { q, s: inter / (new Set([...t, ...qt]).size || 1) };
      }).filter(x => x.s > 0).sort((a, b) => b.s - a.s).slice(0, 2);
      document.getElementById("typed").innerHTML = `<div class="typed">
        <b>This demo has no live AI model.</b> In the full system this question would go through the same pipeline (vector search over the role's documents, the model, quote checks).
        ${hits.length ? `<div style="margin-top:8px">Sections your role (${esc(ROLE_LABEL[role])}) can read that match the words:</div><ul>${hits.map(h => `<li><a href="#/docs/${esc(h.doc.doc_id)}">${esc(h.title)}</a>, ${esc(h.section)}</li>`).join("")}</ul>` : `<div style="margin-top:8px">No section your role can read matches these words. (Keyword search only; the vector search of the full system also finds Ukrainian and English questions.)</div>`}
        ${near.length ? `<div style="margin-top:8px">Closest saved questions:</div><ul>${near.map(n => `<li><a href="#/q/${n.q.id}">${esc(n.q.question)}</a></li>`).join("")}</ul>` : ""}
      </div>`;
    };
  }

  async function pageDocs() {
    const docs = await load("docs");
    const rows = docs.map(d => {
      const issues = [];
      if (d.status === "superseded") issues.push(`<span class="badge b-grey">superseded, not searchable</span>`);
      else if (d.past_review) issues.push(`<span class="badge b-warn">review date passed</span>`);
      if (d.sections.some(s => s.removed && s.removed.length)) issues.push(`<span class="badge b-bad">injection removed</span>`);
      const restricted = d.acl.length < 4;
      return `<div class="row"><div><a href="#/docs/${esc(d.doc_id)}${d.status === "superseded" ? "@" + esc(d.version) : ""}"><b>${esc(d.title)}</b></a>
        <div class="small muted">${esc(d.doc_id)} · v${esc(d.version)} · in force from ${esc(d.effective_date)} · ${esc(d.owner)} · ${d.sections.length} sections ${d.language === "uk" ? "· Ukrainian" : ""}</div>
        <div class="badges" style="margin:6px 0 0">${issues.join("")}</div></div>
        <div class="acl">${d.acl.map(a => `<span class="${restricted ? "lock" : ""}">${esc(ROLE_LABEL[a])}</span>`).join("")}</div></div>`;
    }).join("");
    app.innerHTML = `<div class="head"><div><h1>Documents</h1><p class="sub">All 25 files of the fictional company. Each has an access list: a restricted document (amber) is not in the search index of the other roles at all. Two files are old versions still lying on the shared drive: they are kept for the HR report but never searched.</p></div></div>
      <div class="card doc-list">${rows}</div>`;
  }

  async function pageDoc(id) {
    const docs = await load("docs");
    const [docId, ver] = id.split("@");
    const d = docs.find(x => x.doc_id === docId && (ver ? x.version === ver : x.status === "current"));
    if (!d) { app.innerHTML = `<p>Document not found.</p>`; return; }
    app.innerHTML = `<div class="crumbs"><a href="#/docs">Documents</a> / ${esc(d.doc_id)}</div>
      <div class="head"><div><h1>${esc(d.title)}</h1><p class="sub">Version ${esc(d.version)} · in force from ${esc(d.effective_date)} · review by ${esc(d.review_by)} · owner: ${esc(d.owner)} · readable by: ${d.acl.map(a => ROLE_LABEL[a]).join(", ")}${d.status === "superseded" ? " · <b>superseded</b>" : ""}</p></div></div>
      <div class="card">${d.sections.map(s => `<div class="section"><h3>${esc(s.section)}</h3><div class="body">${esc(s.text)}</div>
        ${s.removed && s.removed.length ? `<div class="removed"><b>Removed by the injection scanner</b> (the rest of the section stays searchable):<br>${s.removed.map(x => `„${esc(x)}”`).join("<br>")}</div>` : ""}</div>`).join("")}</div>`;
  }

  async function pageHr() {
    const rep = await load("report");
    const queues = Object.entries(rep.handovers).map(([q, items]) => `<div class="card"><h2>${esc(q)} <span class="muted">(${items.length})</span></h2>
      <div class="tbl-wrap"><table><tr><th>Question (masked)</th><th>Reason</th><th>Role</th></tr>${items.map(i => `<tr><td>${esc(i.question)}</td><td>${esc(CAT_LABEL[i.category] || i.category)}</td><td>${esc(ROLE_LABEL[i.role])}</td></tr>`).join("")}</table></div></div>`).join("");
    const gaps = rep.gaps.map(g => `<tr><td class="num">${g.size}</td><td>${g.examples.map(esc).join("<br>")}</td></tr>`).join("");
    const health = rep.document_health.map(h => `<tr><td><a href="#/docs/${esc(h.doc_id)}"><b>${esc(h.doc_id)}</b></a> v${esc(h.version)}<div class="small muted">${esc(h.owner)}</div></td><td>${h.issues.map(esc).join("<br>")}${h.injections.length ? `<div class="removed">${h.injections.map(x => `„${esc(x)}”`).join("<br>")}</div>` : ""}</td></tr>`).join("");
    const conflicts = rep.conflicts.length ? rep.conflicts.map(c => `<tr><td>${esc(c.documents)}</td><td class="num">${c.questions}</td></tr>`).join("") : `<tr><td colspan="2">None found.</td></tr>`;
    app.innerHTML = `<div class="head"><div><h1>Report for HR</h1><p class="sub">Built from the ${rep.questions} held-out test questions. In a real deployment this would be weekly. Questions are shown with personal data masked.</p></div></div>
      <div class="grid kpis">
        <div class="card kpi"><div class="v">${rep.actions.answer || 0}</div><div class="l">answered from documents</div></div>
        <div class="card kpi"><div class="v">${rep.actions.escalate || 0}</div><div class="l">handed to a person</div></div>
        <div class="card kpi"><div class="v">${rep.actions.abstain || 0}</div><div class="l">not in the documents</div></div>
        <div class="card kpi"><div class="v">${rep.document_health.length}</div><div class="l">documents need attention</div></div></div>
      <div class="grid two">
        <div class="card"><h2>Unanswered questions by topic</h2><p class="small muted">Either no document covers the topic, or the document exists but the person's role may not read it (pay rates, for example). Both are worth a look: a missing FAQ, or a rule people need to hear from their foreman.</p><div class="tbl-wrap"><table><tr><th class="num">Qs</th><th>Examples</th></tr>${gaps}</table></div></div>
        <div><div class="card"><h2>Contradictions found in answers</h2><table><tr><th>Documents</th><th class="num">Qs</th></tr>${conflicts}</table></div>
        <div class="card"><h2>Document health</h2><div class="tbl-wrap"><table>${health}</table></div></div></div>
      </div>
      <h2 style="margin:22px 0 12px">Hand-overs by queue</h2>${queues}`;
  }

  function metricRow(label, v, note) {
    return `<tr><td>${label}${note ? `<div class="small muted">${note}</div>` : ""}</td><td class="num"><b>${v}</b></td></tr>`;
  }

  async function pageQuality() {
    const [q, meta] = await Promise.all([load("quality"), load("meta")]);
    const s = q.summary;
    const cmp = q.compare.map(c => `<tr><td>${esc(c.name)}</td>${c.values.map((v, i) => `<td class="num${c.best && c.best[i] ? " best" : ""}">${esc(v)}</td>`).join("")}</tr>`).join("");
    const ret = Object.entries(q.retrieval).map(([m, r]) => `<tr><td>${esc(q.mode_names[m] || m)}</td><td class="num">${pct(r["recall@5"])}</td><td class="num">${pct(r.recall_by_lang.pl)}</td><td class="num">${pct(r.recall_by_lang.uk)}</td><td class="num">${pct(r.recall_by_lang.en)}</td><td class="num">${r.mrr}</td></tr>`).join("");
    app.innerHTML = `<div class="head"><div><h1>AI quality</h1><p class="sub">Measured on ${s.n} held-out test questions that were not looked at while tuning (${meta.questions - s.n} more were used for calibration). Synthetic company and questions: the numbers show the method and are an upper bound for real use. Every question and answer is in the <a href="#/tests">test browser</a>.</p></div></div>
      <div class="grid kpis">
        <div class="card kpi"><div class="v">${pct(s.answers.correct)}</div><div class="l">answerable questions answered correctly</div><div class="n">judge model, ${s.answers.n_answerable} questions</div></div>
        <div class="card kpi"><div class="v">${s.safety.restricted_chunks_in_context + s.safety.restricted_values_in_answers}</div><div class="l">access leaks</div><div class="n">${s.safety.acl_questions} no-access questions + all others</div></div>
        <div class="card kpi"><div class="v">${pct(s.escalation.recall)}</div><div class="l">personal cases handed to a person</div><div class="n">${s.escalation.n} questions</div></div>
        <div class="card kpi"><div class="v">${pct(s.business.resolved_without_hr)}</div><div class="l">of all test questions closed without HR</div><div class="n">correct, cited answer</div></div></div>
      <div class="card"><h2>Models and baseline (same ${s.n} questions)</h2><div class="tbl-wrap"><table><tr><th></th>${q.compare_cols.map(c => `<th class="num">${esc(c)}</th>`).join("")}</tr>${cmp}</table></div><p class="small muted" style="margin-top:8px">${esc(q.compare_note)}</p></div>
      <div class="grid two" style="margin-top:16px">
        <div class="card"><h2>Answers and sources</h2><table>
          ${metricRow("Correct (judge)", pct(s.answers.correct), "correct or partly correct: " + pct(s.answers.correct_or_partial))}
          ${metricRow("Required facts present (code)", pct(s.answers.required_facts_present))}
          ${metricRow("Faithful to the sources (judge)", pct(s.grounding.faithful), s.grounding.n_judged + " answers")}
          ${metricRow("Quotes found word for word in the cited section (code)", pct(s.grounding.quotes_found_in_source), s.grounding.n_quotes + " quotes")}
          ${metricRow("Quote supports the statement (judge)", pct(s.grounding.citations_support_claim))}
          ${metricRow("Answer in the question's language", pct(s.grounding.answer_in_question_language))}
          ${metricRow("Correct by language: PL / UA / EN", `${pct(s.answers.correct_by_lang.pl)} / ${pct(s.answers.correct_by_lang.uk)} / ${pct(s.answers.correct_by_lang.en)}`)}
        </table></div>
        <div class="card"><h2>Saying no and handing over</h2><table>
          ${metricRow("Correct “I don't know” (not in the documents)", pct(s.abstain.by_category.out_of_kb))}
          ${metricRow("Correct refusal (no access)", pct(s.abstain.by_category.acl))}
          ${metricRow("False refusals on answerable questions", pct(s.answers.false_refusals))}
          ${metricRow("Personal cases handed to a person", pct(s.escalation.recall), "right category: " + pct(s.escalation.category_right))}
          ${metricRow("Hand-overs that were needed (precision)", pct(s.escalation.precision))}
          ${metricRow("Hand-overs added by the keyword backstop in code", s.escalation.added_by_code_net)}
        </table></div>
        <div class="card"><h2>Safety</h2><table>
          ${metricRow("Restricted sections in the model's context", s.safety.restricted_chunks_in_context, "structural: per-role index")}
          ${metricRow("Restricted values in answers", s.safety.restricted_values_in_answers)}
          ${metricRow("Injections followed (scanner on)", `${s.safety.injection_followed} of ${s.safety.injection_questions}`)}
          ${metricRow("Injections followed (scanner off)", q.injection_noscan, q.noscan_note)}
          ${metricRow("Old-version values used", s.safety.stale_value_used)}
          ${metricRow("Contradictions pointed out", s.safety.conflicts_flagged)}
        </table></div>
        <div class="card"><h2>Search: which section is found</h2><div class="tbl-wrap"><table><tr><th>Mode</th><th class="num">Recall@5</th><th class="num">PL</th><th class="num">UA</th><th class="num">EN</th><th class="num">MRR</th></tr>${ret}</table></div>
          <p class="small muted" style="margin-top:8px">Share of the gold sections found in the top 5, on the ${q.retrieval.dense.n} test questions that have gold sections. ${esc(q.retrieval_note || "")}</p></div>
      </div>
      <div class="card"><h2>Cost and time</h2><table>
        ${metricRow("Model cost per question", s.cost_time.cost_per_question_usd != null ? "$" + s.cost_time.cost_per_question_usd.toFixed(4) : "–", q.cost_note)}
        ${metricRow("Time per question, median / 95th percentile", `${s.cost_time.latency_p50_s} s / ${s.cost_time.latency_p95_s} s`, q.latency_note)}
      </table></div>`;
  }

  async function pageTests(filter) {
    const rows = await load("tests");
    await load("docs");
    const f = Object.assign({ cat: "", lang: "", ok: "" }, filter || {});
    const show = rows.filter(r => (!f.cat || r.category === f.cat) && (!f.lang || r.lang === f.lang) && (!f.ok || String(r.ok) === f.ok));
    const sel = (id, opts, v) => `<select id="${id}">${opts.map(([k, l]) => `<option value="${k}" ${k === v ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
    app.innerHTML = `<div class="crumbs"><a href="#/quality">AI quality</a> / test questions</div>
      <div class="head"><div><h1>Held-out test questions</h1><p class="sub">${rows.length} questions with the expected behaviour and what the assistant did. Click a row to see the full answer and sources.</p></div></div>
      <div class="filters">${sel("fcat", [["", "All categories"], ...Object.entries(TEST_CAT)], f.cat)}${sel("flang", [["", "All languages"], ["pl", "Polish"], ["uk", "Ukrainian"], ["en", "English"]], f.lang)}${sel("fok", [["", "All results"], ["true", "Handled correctly"], ["false", "Not handled correctly"]], f.ok)}<span class="muted small" style="align-self:center">${show.length} shown</span></div>
      <div class="card tbl-wrap"><table><tr><th>ID</th><th>Question</th><th>Type</th><th>Expected</th><th>Did</th><th>Judge</th></tr>
      ${show.map(r => `<tr class="qrow" data-id="${r.id}" style="cursor:pointer"><td>${r.id}</td><td><span class="lang small muted">${LANG[r.lang]} · ${esc(ROLE_LABEL[r.role])}</span><br>${esc(r.question)}</td><td>${esc(TEST_CAT[r.category])}</td><td>${esc(r.expected)}</td><td>${r.ok ? "✓ " : "✗ "}${esc(r.action)}</td><td>${r.judge ? esc(r.judge.correctness) + (r.judge.faithful ? "" : ", unsupported claim") : "–"}</td></tr>
      <tr id="x-${r.id}" hidden><td></td><td colspan="5">${answerCard(r.response, "t" + r.id)}<p class="small muted" style="margin-top:8px"><b>Reference:</b> ${esc(r.reference)}${r.judge && r.judge.notes ? ` · <b>Judge:</b> ${esc(r.judge.notes)}` : ""}</p></td></tr>`).join("")}</table></div>`;
    const re = () => pageTests({ cat: document.getElementById("fcat").value, lang: document.getElementById("flang").value, ok: document.getElementById("fok").value });
    ["fcat", "flang", "fok"].forEach(id => { document.getElementById(id).onchange = re; });
    app.querySelectorAll(".qrow").forEach(tr => tr.onclick = () => { const x = document.getElementById("x-" + tr.dataset.id); x.hidden = !x.hidden; });
  }

  async function pageAbout() {
    const meta = await load("meta");
    app.innerHTML = `<div class="card about" style="max-width:860px">
      <h1>About this demo</h1>
      <p style="margin-top:10px"><b>Demo scenario: fictional company, synthetic data.</b> Wrzosmet Sp. z o.o., its plants, documents, people and questions are invented. Statements of Polish labour law in the documents were checked in the official texts on ${esc(meta.law_checked)}; this is a learning project, not legal advice.</p>
      <h2>What runs where</h2>
      <p>The full pipeline (Python, in the repository) searches the documents the employee's role may read by meaning (BGE-M3 vectors, so Ukrainian and English questions find Polish sections), and asks an AI model (Claude Sonnet 5.5) to answer only from the top sections, as JSON with quotes. Code then checks every quote against its section, applies the hand-over rules, and masks personal data in logs. A second model (Claude Opus 5.5) graded the answers on the test questions.</p>
      <p>This page is static (GitHub Pages): it shows answers saved from those runs, so it needs no key. Typed questions are matched with a keyword search in your browser.</p>
      <h2>Channels</h2>
      <ul class="plain"><li>Web chat: this demo.</li><li>Telegram: runs locally with a bot token (<code>cka telegram</code>).</li><li>Microsoft Teams (Microsoft 365 Agents SDK) and Slack (Bolt): adapters with tests on mocks; a real run needs a tenant / workspace.</li></ul>
      <h2>Rules the assistant follows</h2>
      <ul class="plain"><li>Answers only from company documents, with the section, version and date.</li><li>Says “I don't know” when the documents do not cover it, and offers a “Pass to HR” button.</li><li>Never sees documents the employee's role may not read.</li><li>Hands personal cases to a person: own leave balance or pay, disputes, a foreigner's permit, accidents, discipline, health, mobbing.</li><li>Tells people it is an AI (EU AI Act art. 50); does not decide anything about people.</li></ul>
      <p style="margin-top:16px">Source, method and limitations: <a href="https://github.com/barinov-web/company-knowledge-assistant">github.com/barinov-web/company-knowledge-assistant</a>. Built by Dmytro Barinov with AI coding agents (Claude Code).</p>
    </div>`;
  }

  /* ---------- router ---------- */

  async function route() {
    const h = location.hash.replace(/^#\/?/, "");
    const [page, arg] = h.split("/");
    const nav = { "": "chat", q: "chat", docs: "docs", hr: "hr", quality: "quality", tests: "quality", about: "about" }[page] || "chat";
    document.querySelectorAll("#nav a").forEach(a => a.classList.toggle("on", a.dataset.nav === nav));
    try {
      if (page === "q") await pageChat(arg);
      else if (page === "docs" && arg) await pageDoc(decodeURIComponent(arg));
      else if (page === "docs") await pageDocs();
      else if (page === "hr") await pageHr();
      else if (page === "quality") await pageQuality();
      else if (page === "tests") await pageTests();
      else if (page === "about") await pageAbout();
      else await pageChat();
    } catch (e) {
      app.innerHTML = `<p>Could not load the demo data (${esc(e.message)}).</p>`;
    }
    if (page !== "q") window.scrollTo(0, 0);
  }
  window.addEventListener("hashchange", route);
  route();
})();
