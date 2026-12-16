/* PolicyPair UI — no framework, no build step. All server text is inserted with
   textContent, never innerHTML. */
(() => {
  "use strict";

  const T = {
    en: {
      tagline: "Bilingual answers from Treasury Board policy, cited to the clause.",
      notice: "Unofficial prototype. Not a Government of Canada service. Answers are generated from public policy text and may be wrong; always confirm against the linked source.",
      ask_label: "Your question", placeholder: "e.g. Who must approve a Level IV automated decision system?",
      answer_lang: "Answer language", auto: "Auto", compare: "Compare EN / FR answers", ask: "Ask",
      thinking: "Searching both official languages and drafting a cited answer…",
      answer_in: { en: "Answer in English", fr: "Answer in French" },
      sources: "Sources cited", cached: "cached", searched_as: "Searched as", none: "No section was cited. The excerpts may not answer this question.",
      show_other: { en: "Show the English text", fr: "Show the French text" },
      hide_other: "Hide paired text",
      open: { en: "Open English source", fr: "Open French source" },
      agree_title: "EN / FR agreement",
      agree_shared: (n) => `${n} provision${n === 1 ? "" : "s"} cited in both`,
      agree_only: (L, n) => `${n} only in ${L.toUpperCase()}`,
      agree_full: "Both answers rest on the same provisions.",
      agree_partial: "The answers partly differ in what they cite. Compare the sources.",
      meta: (h) => `Backend: ${h.backend} (${Object.values(h.models).join(" · ")}) · ${h.documents.length} instruments · ${h.pairs} paired provisions`,
      examples: "Try:", err: "Something went wrong: ",
      demo: "Demo mode: no API key is configured, so only the example questions below work. Their answers are real recorded Cohere responses.",
      errors: {
        rate: "Too many questions in a row. Please wait a minute.", budget: "This demo has reached its daily question budget. Please try again tomorrow.",
        demo_only: "Demo mode only has recorded answers to the example questions. Add a Cohere API key to ask your own.",
        quota: "The Cohere API key has used up its monthly quota.", busy: "The model service is busy. Please try again in a minute.",
        backend: "The model service returned an error. Please try again.",
      },
      toggle: "Français", toggle_aria: "Changer la langue de l’interface en français",
    },
    fr: {
      tagline: "Des réponses bilingues tirées des politiques du Conseil du Trésor, citées à l’article près.",
      notice: "Prototype non officiel. Ce n’est pas un service du gouvernement du Canada. Les réponses sont générées à partir de textes publics et peuvent être erronées; vérifiez toujours la source liée.",
      ask_label: "Votre question", placeholder: "p. ex. Qui doit approuver un système décisionnel automatisé de niveau IV?",
      answer_lang: "Langue de la réponse", auto: "Auto", compare: "Comparer les réponses EN / FR", ask: "Demander",
      thinking: "Recherche dans les deux langues officielles et rédaction d’une réponse citée…",
      answer_in: { en: "Réponse en anglais", fr: "Réponse en français" },
      sources: "Sources citées", cached: "en cache", searched_as: "Recherche effectuée avec", none: "Aucun article n’a été cité. Les extraits ne répondent peut-être pas à la question.",
      show_other: { en: "Afficher le texte anglais", fr: "Afficher le texte français" },
      hide_other: "Masquer le texte apparié",
      open: { en: "Ouvrir la source anglaise", fr: "Ouvrir la source française" },
      agree_title: "Concordance EN / FR",
      agree_shared: (n) => `${n} disposition${n > 1 ? "s" : ""} citée${n > 1 ? "s" : ""} dans les deux`,
      agree_only: (L, n) => `${n} seulement en ${L.toUpperCase()}`,
      agree_full: "Les deux réponses reposent sur les mêmes dispositions.",
      agree_partial: "Les réponses diffèrent en partie dans leurs citations. Comparez les sources.",
      meta: (h) => `Moteur : ${h.backend} (${Object.values(h.models).join(" · ")}) · ${h.documents.length} instruments · ${h.pairs} dispositions appariées`,
      examples: "Essayez :", err: "Une erreur s’est produite : ",
      demo: "Mode démo : aucune clé d’API n’est configurée; seules les questions d’exemple ci-dessous fonctionnent. Leurs réponses sont de vraies réponses de Cohere enregistrées.",
      errors: {
        rate: "Trop de questions de suite. Veuillez patienter une minute.", budget: "Cette démo a atteint son budget quotidien de questions. Veuillez réessayer demain.",
        demo_only: "Le mode démo ne contient que les réponses enregistrées aux questions d’exemple. Ajoutez une clé d’API Cohere pour poser les vôtres.",
        quota: "La clé d’API Cohere a épuisé son quota mensuel.", busy: "Le service de modèles est occupé. Veuillez réessayer dans une minute.",
        backend: "Le service de modèles a renvoyé une erreur. Veuillez réessayer.",
      },
      toggle: "English", toggle_aria: "Change the interface language to English",
    },
  };

  const $ = (s, r = document) => r.querySelector(s);
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };

  let ui = "en";
  try { ui = localStorage.getItem("pp-ui") || (navigator.language || "en").slice(0, 2); } catch (_) {}
  if (!T[ui]) ui = "en";
  let examples = { en: [], fr: [] };
  let health = null;
  let last = null; // last response, re-rendered on UI language switch

  function applyUi() {
    const t = T[ui];
    document.documentElement.lang = ui;
    document.querySelectorAll("[data-i18n]").forEach((n) => { n.textContent = t[n.dataset.i18n]; });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((n) => { n.placeholder = t[n.dataset.i18nPlaceholder]; });
    document.querySelectorAll("[data-i18n-aria]").forEach((n) => { n.setAttribute("aria-label", t[n.dataset.i18nAria]); });
    const btn = $("#ui-lang");
    btn.textContent = t.toggle;
    btn.setAttribute("aria-label", t.toggle_aria);
    btn.lang = ui === "en" ? "fr" : "en";
    renderExamples();
    if (health) {
      const demo = health.backend === "demo";
      $("#demo-note").hidden = !demo;
      $("#demo-note").textContent = t.demo;
      $("#compare").disabled = demo;             // compare needs answers that were not recorded
      $("#compare").closest("label").hidden = demo;
      $("#meta").textContent = t.meta(health);
      const L = health.licence, fr = ui === "fr";
      const lic = $("#licence");
      lic.replaceChildren(document.createTextNode((fr ? L.attribution_fr : L.attribution) + " "));
      const a = el("a", null, fr ? "Conditions d’utilisation" : "Terms of use");
      a.href = fr ? L.url_fr : L.url; a.target = "_blank"; a.rel = "noopener";
      lic.append(a);
    }
    if (last) render(last);
  }

  function renderExamples() {
    const box = $("#examples");
    box.replaceChildren(el("span", "sr", T[ui].examples));
    for (const ex of (examples[ui] || [])) {
      const b = el("button", "chip", ex.question);
      b.type = "button";
      b.addEventListener("click", () => { $("#q").value = ex.question; submit(); });
      box.append(b);
    }
  }

  function setStatus(msg, kind) {
    const s = $("#status");
    s.className = "status" + (kind === "err" ? " err" : "");
    s.replaceChildren();
    if (kind === "busy") s.append(el("span", "spinner"));
    if (msg) s.append(document.createTextNode(msg));
  }

  // ---------------------------------------------------------------- rendering

  function answerText(a, root) {
    // Split the answer at citation span boundaries; wrap cited spans and add [n] buttons.
    const p = el("p", "answer-text");
    const spans = [...a.spans].sort((x, y) => x.start - y.start || x.end - y.end);
    let pos = 0;
    for (const s of spans) {
      if (s.start < pos) continue; // overlapping span: keep the first
      if (s.start > pos) p.append(document.createTextNode(a.text.slice(pos, s.start)));
      const w = el("span", "cite-span", a.text.slice(s.start, s.end));
      w.dataset.refs = s.refs.join(" ");
      p.append(w);
      for (const n of s.refs) {
        const r = el("button", "ref", `[${n}]`);
        r.type = "button";
        r.setAttribute("aria-label", `${T[ui].sources} ${n}`);
        r.addEventListener("click", () => focusSource(root, n));
        p.append(r);
      }
      pos = s.end;
    }
    if (pos < a.text.length) p.append(document.createTextNode(a.text.slice(pos)));
    return p;
  }

  function focusSource(root, n) {
    const card = root.querySelector(`.src[data-n="${n}"]`);
    if (!card) return;
    card.scrollIntoView({ behavior: "smooth", block: "nearest" });
    card.classList.add("flash");
    setTimeout(() => card.classList.remove("flash"), 1400);
    card.querySelector("a")?.focus({ preventScroll: true });
  }

  function highlight(root, n, on) {
    root.querySelectorAll(".cite-span").forEach((s) => {
      if (s.dataset.refs.split(" ").includes(String(n))) s.classList.toggle("on", on);
    });
  }

  function excerpt(c, label) {
    const pre = el("p", "excerpt");
    pre.lang = c.lang;
    pre.append(el("span", "xl", label), document.createTextNode(c.text));
    return pre;
  }

  function sourceCard(src, root) {
    const t = T[ui];
    const li = el("li", "src");
    li.dataset.n = src.n;
    li.id = `${root.dataset.lang}-src-${src.n}`;
    const top = el("div", "src-top");
    top.append(el("span", "num", String(src.n)), el("span", "src-label", src.label));
    top.lastChild.lang = src.lang;
    li.append(top);
    const path = el("p", "src-path", `${src.title} › ${src.heading_path.join(" › ")}`);
    path.lang = src.lang;
    li.append(path);

    const body = el("div", "src-body");
    body.append(excerpt(src, src.lang.toUpperCase()));
    li.append(body);

    const links = el("div", "src-links");
    const a1 = el("a", null, t.open[src.lang]);
    a1.href = src.url; a1.target = "_blank"; a1.rel = "noopener";
    links.append(a1);
    if (src.other) {
      const a2 = el("a", null, t.open[src.other.lang]);
      a2.href = src.other.url; a2.target = "_blank"; a2.rel = "noopener"; a2.hreflang = src.other.lang;
      const tog = el("button", "link", t.show_other[src.other.lang]);
      tog.type = "button";
      tog.setAttribute("aria-expanded", "false");
      tog.addEventListener("click", () => {
        const open = tog.getAttribute("aria-expanded") === "true";
        if (open) {
          body.lastChild.remove();
          body.classList.remove("pair");
        } else {
          body.append(excerpt(src.other, src.other.lang.toUpperCase()));
          body.classList.add("pair");
        }
        tog.setAttribute("aria-expanded", String(!open));
        tog.textContent = open ? t.show_other[src.other.lang] : t.hide_other;
      });
      links.append(a2, tog);
    }
    li.append(links);
    li.addEventListener("mouseenter", () => highlight(root, src.n, true));
    li.addEventListener("mouseleave", () => highlight(root, src.n, false));
    li.addEventListener("focusin", () => highlight(root, src.n, true));
    li.addEventListener("focusout", () => highlight(root, src.n, false));
    return li;
  }

  function answerCard(a) {
    const t = T[ui];
    const node = $("#tpl-answer").content.firstElementChild.cloneNode(true);
    node.dataset.lang = a.lang;
    node.lang = a.lang;
    $(".lang", node).textContent = a.lang.toUpperCase();
    $("h2", node).textContent = t.answer_in[a.lang];
    $("h2", node).lang = ui;
    if (a.cached) { const c = $(".cached", node); c.hidden = false; c.textContent = t.cached; }
    $(".answer-text", node).replaceWith(answerText(a, node));
    if (a.rewrite && a.rewrite[a.lang]) {
      const rw = el("p", "rewrite");
      rw.append(el("span", "xl", t.searched_as + " "));
      const q = el("span", null, a.rewrite[a.lang]);
      q.lang = a.lang;
      rw.append(q);
      $(".answer-text", node).after(rw);
    }
    $(".src-h", node).textContent = t.sources;
    $(".src-h", node).lang = ui;
    const ol = $(".sources", node);
    if (!a.sources.length) ol.replaceWith(el("p", "empty", t.none));
    for (const s of a.sources) ol.append(sourceCard(s, node));
    return node;
  }

  function agreementBar(res) {
    const t = T[ui];
    const g = res.agreement;
    const langs = Object.keys(res.answers);
    const bar = el("div", "agree");
    bar.append(el("strong", null, t.agree_title));
    const full = !langs.some((L) => (g["only_" + L] || []).length);
    bar.append(el("span", full ? "good" : "meh", full ? t.agree_full : t.agree_partial));
    bar.append(el("span", null, t.agree_shared(g.shared.length)));
    for (const L of langs) {
      const n = (g["only_" + L] || []).length;
      if (n) bar.append(el("span", null, t.agree_only(L, n)));
    }
    return bar;
  }

  function render(res) {
    const out = $("#results");
    out.replaceChildren();
    const langs = Object.keys(res.answers);
    if (res.agreement) out.append(agreementBar(res));
    const grid = el("div", "grid" + (langs.length > 1 ? " two" : ""));
    for (const L of langs) grid.append(answerCard(res.answers[L]));
    out.append(grid);
  }

  // ---------------------------------------------------------------- actions

  async function submit(ev) {
    ev?.preventDefault();
    const q = $("#q").value.trim();
    if (q.length < 3) { $("#q").focus(); return; }
    const lang = document.querySelector('input[name="lang"]:checked').value;
    const compare = $("#compare").checked;
    const go = $("#go");
    go.disabled = true;
    setStatus(T[ui].thinking, "busy");
    try {
      const r = await fetch("/api/ask", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q, lang, compare }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok && T[ui].errors[data.code]) { setStatus(T[ui].errors[data.code], "err"); return; }
      if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : `HTTP ${r.status}`);
      last = data;
      setStatus("");
      render(data);
    } catch (e) {
      setStatus(T[ui].err + e.message, "err");
    } finally {
      go.disabled = false;
    }
  }

  $("#ask").addEventListener("submit", submit);
  $("#q").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submit(e);
  });
  $("#ui-lang").addEventListener("click", () => {
    ui = ui === "en" ? "fr" : "en";
    try { localStorage.setItem("pp-ui", ui); } catch (_) {}
    applyUi();
  });

  Promise.all([
    fetch("/api/health").then((r) => r.json()),
    fetch("/api/examples").then((r) => r.json()),
  ]).then(([h, ex]) => {
    health = h; examples = ex;
    applyUi();
  }).catch(() => applyUi());
})();
