// tool-benchmark site: no dependencies, no tracking.
(function () {
  "use strict";

  // Repo is derived from the GitHub Pages URL (<owner>.github.io/<repo>/), so forks work with no edits.
  var FALLBACK_REPO = "amallia/tool-benchmark";
  function detectRepo() {
    var h = location.hostname, parts = location.pathname.split("/").filter(Boolean);
    if (/\.github\.io$/.test(h)) {
      var owner = h.split(".")[0];
      return owner + "/" + (parts[0] || owner + ".github.io");
    }
    return FALLBACK_REPO;
  }
  var REPO = detectRepo();
  var GIT = "git+https://github.com/" + REPO;
  var UVX = "uvx --from " + GIT + " tool-benchmark";
  var server = { command: "uvx", args: ["--from", GIT, "tool-benchmark-mcp"] };
  var CONFIG_JSON = JSON.stringify({ "tool-benchmark": server }, null, 2);
  var DESKTOP_JSON = JSON.stringify({ mcpServers: { "tool-benchmark": server } }, null, 2);

  function fill(t) {
    return t.replace(/\{REPO\}/g, REPO).replace(/\{UVX\}/g, UVX)
      .replace(/\{CONFIG_JSON\}/g, CONFIG_JSON).replace(/\{DESKTOP_JSON\}/g, DESKTOP_JSON);
  }
  document.querySelectorAll("[data-tpl]").forEach(function (el) { el.textContent = fill(el.getAttribute("data-tpl")); });
  document.querySelectorAll("[data-repo-link]").forEach(function (a) { a.href = "https://github.com/" + REPO; });
  document.querySelectorAll("[data-repo-href]").forEach(function (a) {
    a.href = "https://github.com/" + REPO + a.getAttribute("data-repo-href");
  });

  // One-click deep links (formats from Cursor's and VS Code's MCP install-link docs)
  var links = {
    cursor: "cursor://anysphere.cursor-deeplink/mcp/install?name=tool-benchmark&config=" +
      encodeURIComponent(btoa(JSON.stringify(server))),
    vscode: "vscode:mcp/install?" + encodeURIComponent(JSON.stringify(Object.assign({ name: "tool-benchmark" }, server))),
    "vscode-insiders": "vscode-insiders:mcp/install?" +
      encodeURIComponent(JSON.stringify(Object.assign({ name: "tool-benchmark" }, server)))
  };
  document.querySelectorAll("[data-deeplink]").forEach(function (a) { a.href = links[a.getAttribute("data-deeplink")]; });

  // Tabs
  var tabs = document.querySelectorAll("[role=tab]");
  function show(name) {
    tabs.forEach(function (t) { t.setAttribute("aria-selected", String(t.dataset.tab === name)); });
    document.querySelectorAll("[data-panel]").forEach(function (p) { p.hidden = p.dataset.panel !== name; });
  }
  tabs.forEach(function (t) { t.addEventListener("click", function () { show(t.dataset.tab); }); });
  var ua = navigator.userAgent;
  if (/Cursor\//.test(ua)) show("cursor");

  // Copy buttons
  document.querySelectorAll(".copy").forEach(function (b) {
    b.addEventListener("click", function () {
      var text = b.parentElement.querySelector("code").textContent;
      navigator.clipboard.writeText(text).then(function () {
        b.textContent = "Copied"; setTimeout(function () { b.textContent = "Copy"; }, 1400);
      });
    });
  });

  // Results registry (all values are community-submitted: always escape)
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function safeUrl(u) { return /^https:\/\//.test(u || "") ? esc(u) : "#"; }
  function num(x, d) { return x == null ? "–" : Number(x).toFixed(d); }
  var VCLASS = { CONFIRMED: "ok", PARTIAL: "warn", REFUTED: "bad" };

  function render(list) {
    var box = document.getElementById("bundles");
    var cat = document.getElementById("cat").value;
    var items = list.filter(function (b) { return !cat || b.category === cat; });
    if (!items.length) {
      box.innerHTML = '<p class="empty">No verified results yet' + (cat ? " in this category" : "") +
        '. <a href="https://github.com/' + esc(REPO) + '/blob/main/registry/README.md">Be the first to submit one →</a></p>';
      return;
    }
    box.innerHTML = items.map(function (b) {
      var v = b.verification || {}, s = v.summary || {}, provs = s.providers || [];
      var max = Math.max.apply(null, provs.map(function (p) { return p.score || 0; }).concat([1e-9]));
      var atts = (v.attestations || []).map(function (a) {
        return '<span class="pill ' + (VCLASS[a.verdict] || "") + '" title="by ' + esc(a.by) + " on " + esc((a.at || "").slice(0, 10)) +
          '">' + esc(a.verdict) + "</span>";
      }).join(" ");
      var rows = provs.map(function (p, i) {
        return "<tr><td>" + (i + 1) + "</td><td>" + esc(p.name) + "</td><td>" +
          '<span class="bar" style="width:' + Math.round(80 * (p.score || 0) / max) + 'px"></span>' + num(p.score, 3) +
          (p.ci95 ? ' <span class="dim">[' + num(p.ci95[0], 3) + "–" + num(p.ci95[1], 3) + "]</span>" : "") +
          "</td><td>" + num(p.p50_ms, 0) + "</td><td>" + (p.cost_per_1k_usd == null ? "–" : "$" + num(p.cost_per_1k_usd, 2)) +
          "</td><td>" + esc(p.evidence_level || "") + "</td></tr>";
      }).join("");
      return '<article class="bundle"><header><h3>' + esc(b.title) + '</h3><span class="pill ' +
        (v.verdict === "VERIFIED" ? "ok" : "warn") + '">' + esc(v.verdict) + "</span></header>" +
        '<p class="meta">' + esc(b.category) + " · by " +
        (b.author && b.author.github ? '<a href="https://github.com/' + esc(b.author.github) + '">@' + esc(b.author.github) + "</a>" : esc((b.author || {}).name)) +
        " · sealed " + esc((v.sealed_at || "").slice(0, 10)) + " · " + esc(s.n_queries) + " queries · k=" + esc(s.k) +
        " · root <code>" + esc((b.root || "").slice(0, 12)) + "</code>" +
        (v.withheld ? " · " + esc(v.withheld) + " files withheld" : "") +
        "<br>Replications: " + (atts || '<span class="dim">none yet, <a href="https://github.com/' + esc(REPO) +
        '/issues/new?template=replication.yml">replicate it</a></span>') +
        (b.disclosure ? "<br>Disclosure: " + esc(b.disclosure) : "") + "</p>" +
        '<div class="tw"><table><thead><tr><th>#</th><th>Provider</th><th>' + esc(s.primary_metric) +
        " (95% CI)</th><th>p50 ms</th><th>$/1k</th><th>Evidence</th></tr></thead><tbody>" + rows + "</tbody></table></div>" +
        '<div class="links">' + (b.report_url ? '<a href="' + safeUrl(b.report_url) + '">Full report</a>' : "") +
        '<a href="' + safeUrl(b.bundle_url) + '">Download bundle</a>' +
        '<span class="dim">Verify: <code>' + esc(UVX) + " verify bundle.tar.gz" +
        (b.author && b.author.github ? " --github " + esc(b.author.github) : "") + "</code></span></div></article>";
    }).join("");
  }

  fetch("data/registry.json", { cache: "no-cache" }).then(function (r) { return r.json(); }).then(function (d) {
    var list = d.bundles || [];
    var sel = document.getElementById("cat");
    Array.from(new Set(list.map(function (b) { return b.category; }))).sort().forEach(function (c) {
      var o = document.createElement("option"); o.value = c; o.textContent = c; sel.appendChild(o);
    });
    sel.addEventListener("change", function () { render(list); });
    render(list);
  }).catch(function () { render([]); });
})();
