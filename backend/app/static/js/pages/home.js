(async function () {
  const E = window.EduPath, t = E.t, esc = E.esc, app = E.app();
  const user = await E.boot({});
  app.innerHTML = '<section class="hero"><div><h1>' + esc(t("hero_title")) + '</h1><p class="lead mt-3">' + esc(t("hero_text")) + '</p><div class="d-flex gap-2 flex-wrap mt-4">' +
    (user ? '<a class="btn btn-primary btn-lg" href="' + E.home(user) + '">' + esc(t("go_home")) + "</a>" : '<a class="btn btn-primary btn-lg" href="/register">' + esc(t("create_account")) + '</a><a class="btn btn-outline-primary btn-lg" href="/login">' + esc(t("login")) + "</a>") +
    '<a class="btn btn-outline-primary btn-lg" href="/opportunities">' + esc(t("browse")) + '</a></div><p class="hint mt-3">' + esc(t("honest_note")) + '</p></div>' +
    '<div><h2 class="h4 mb-2">' + esc(t("closing_soon")) + '</h2><div id="soon">' + E.loading(3) + '</div></div></section><div id="cats"></div>';
  E.load(E.$("#soon"), async () => {
    const r = await E.apiFull("/opportunities", { query: { sort: "deadline", per_page: 5 } });
    E.$("#soon").innerHTML = r.data.length ? r.data.map((o) => E.oppCard(o)).join("") : E.empty(t("none_yet"), t("none_yet_text"));
  });
  try {
    const cats = await E.ref.categories();
    E.$("#cats").innerHTML = '<h2 class="h4 mb-2">' + esc(t("categories")) + '</h2><div>' + cats.map((c) => '<a class="pill info me-1 mb-1 text-decoration-none" href="/opportunities?category=' + esc(c.slug) + '">' + esc(E.catName(c)) + "</a>").join("") + "</div>";
  } catch (e) { /* optional */ }
})();
