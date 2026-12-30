(async function () {
  const E = window.EduPath, t = E.t, esc = E.esc, app = E.app();
  await E.boot({ roles: ["student"], title: "nav_assistant" });
  let cid = null;
  app.innerHTML = '<div class="pagehead"><div><h1>' + esc(t("assist_title")) + "</h1><p>" + esc(t("assist_text")) + '</p></div><button class="btn btn-outline-primary btn-sm" id="newChat">' + esc(t("new_chat")) + '</button></div><div class="row g-3"><div class="col-lg-3"><div class="panel" id="convs">' + E.loading(1) +
    '</div></div><div class="col-lg-9"><div class="panel chat"><div class="log" id="log" aria-live="polite" tabindex="0"></div><div class="mt-2" id="sugg"></div><form id="f" class="d-flex gap-2 mt-2" novalidate><label class="visually-hidden" for="m">' + esc(t("your_message")) + '</label><input class="form-control" id="m" name="message" maxlength="1000" autocomplete="off" placeholder="' + esc(t("assist_placeholder")) + '"><button class="btn btn-primary" type="submit">' + esc(t("send")) + "</button></form></div></div></div>";
  const log = E.$("#log");
  const bubble = (m) => '<div class="msg ' + (m.role === "user" ? "user" : "bot") + '">' + esc(m.content) +
    (m.sources && m.sources.length ? '<div class="src">' + esc(t("sources")) + ": " + m.sources.map((s) => '<a href="/opportunities/' + s.opportunity_id + '">' + esc(s.title) + "</a>").join(" · ") + "</div>" : "") + "</div>";
  const welcome = () => { log.innerHTML = '<div class="msg bot">' + esc(t("assist_welcome")) + "</div>"; E.$("#sugg").innerHTML = ["sugg_1", "sugg_2", "sugg_3"].map((k) => '<button type="button" class="pill info me-1 mb-1 border-0" data-q="' + esc(t(k)) + '">' + esc(t(k)) + "</button>").join(""); E.$$("[data-q]").forEach((b) => (b.onclick = () => send(b.dataset.q))); };
  async function convs() {
    try {
      const r = await E.apiFull("/assistant/conversations", { query: { per_page: 15 } });
      E.$("#convs").innerHTML = '<h2 class="h6">' + esc(t("history")) + "</h2>" + (r.data.length ? r.data.map((c) => '<div class="d-flex justify-content-between align-items-start gap-1 mb-1"><button class="btn btn-link text-start p-0 small" data-c="' + c.id + '">' + esc(c.title || "…") + '</button><button class="btn btn-link text-danger p-0 small" data-d="' + c.id + '" aria-label="' + esc(t("remove")) + '">×</button></div>').join("") : '<p class="small muted mb-0">' + esc(t("no_chats")) + "</p>");
      E.$$("[data-c]").forEach((b) => (b.onclick = async () => { try { const c = await E.api("/assistant/conversations/" + b.dataset.c); cid = c.id; log.innerHTML = c.messages.map(bubble).join(""); E.$("#sugg").innerHTML = ""; log.scrollTop = log.scrollHeight; } catch (e) { E.fail(e); } }));
      E.$$("[data-d]").forEach((b) => (b.onclick = async () => { if (!confirm(t("confirm_remove"))) return; try { await E.api("/assistant/conversations/" + b.dataset.d, { method: "DELETE" }); if (String(cid) === b.dataset.d) { cid = null; welcome(); } convs(); } catch (e) { E.fail(e); } }));
    } catch (e) { E.$("#convs").innerHTML = E.errorBox(e); }
  }
  async function send(text) {
    text = (text || "").trim(); if (!text) return;
    E.$("#sugg").innerHTML = "";
    if (log.querySelector(".msg.bot") && !cid && log.children.length === 1) log.innerHTML = "";
    log.insertAdjacentHTML("beforeend", bubble({ role: "user", content: text }) + '<div class="msg bot" id="typing">…</div>');
    log.scrollTop = log.scrollHeight; E.$("#m").value = "";
    const btn = E.$("#f button"); btn.disabled = true;
    try {
      const r = await E.api("/assistant/chat", { method: "POST", body: { message: text, conversation_id: cid || undefined, language: E.lang } });
      cid = r.conversation_id; E.$("#typing").remove(); log.insertAdjacentHTML("beforeend", bubble(r.assistant_message)); convs();
    } catch (e) { const ty = E.$("#typing"); if (ty) ty.remove(); log.insertAdjacentHTML("beforeend", '<div class="msg bot" role="alert">' + esc(E.errText(e)) + "</div>"); }
    finally { btn.disabled = false; log.scrollTop = log.scrollHeight; E.$("#m").focus(); }
  }
  E.$("#f").onsubmit = (ev) => { ev.preventDefault(); send(E.$("#m").value); };
  E.$("#newChat").onclick = () => { cid = null; welcome(); };
  welcome(); convs();
})();
