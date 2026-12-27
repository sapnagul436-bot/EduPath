/* Runs in <head>: chooses language/direction and the matching Bootstrap build before first paint. */
(function () {
  var lang = "en";
  try { lang = localStorage.getItem("edupath.lang") || "en"; } catch (e) {}
  if (lang !== "ur") lang = "en";
  var h = document.documentElement;
  h.lang = lang; h.dir = lang === "ur" ? "rtl" : "ltr";
  document.write('<link rel="stylesheet" href="/static/vendor/bootstrap' + (lang === "ur" ? ".rtl" : "") + '.min.css">');
  document.write('<link rel="stylesheet" href="/static/css/app.css">');
})();
