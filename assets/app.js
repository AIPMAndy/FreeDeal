(() => {
  const PAGE = 60;
  const state = { data: null, status: null, category: "全部", q: "", onlyNew: false, onlyFree: false, shown: PAGE };
  const $ = (id) => document.getElementById(id);

  const fmt = new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false,
  });
  function beijing(value) {
    if (!value) return "—";
    const d = new Date(value);
    return Number.isNaN(d.getTime()) ? "—" : fmt.format(d).replace(/\//g, "-") + "（北京时间）";
  }
  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }
  function safeUrl(url) {
    try {
      const u = new URL(url, location.href);
      return u.protocol === "https:" || u.protocol === "http:" ? u.href : "#";
    } catch { return "#"; }
  }

  function renderMeta() {
    const { data, status } = state;
    $("meta-checked").textContent = beijing(data.generatedAt);
    $("meta-count").textContent = (data.count ?? data.deals.length) + " 条";
    $("meta-new").textContent = data.hasPreviousSnapshot ? (data.newIds || []).length + " 条" : "首次采集，无对比";
    const sources = (status && status.sources) || [];
    const label = { ok: "正常", partial: "部分失败", unavailable: "失败，显示上次数据", disabled: "未启用" };
    const active = sources.filter((s) => s.enabled);
    $("meta-sources").textContent = active.length
      ? active.map((s) => s.name + "：" + (label[s.status] || s.status)).join("；")
      : "—";
    if (!data.hasPreviousSnapshot) $("only-new").disabled = true;
  }

  function renderChips() {
    const { data } = state;
    const cats = ["全部", ...(data.categories || [])];
    const counts = data.categoryCounts || {};
    const box = $("chips");
    box.replaceChildren();
    for (const cat of cats) {
      const b = el("button", "chip");
      b.type = "button";
      b.append(cat);
      const n = cat === "全部" ? data.deals.length : counts[cat] || 0;
      b.append(el("small", null, String(n)));
      b.setAttribute("aria-pressed", String(state.category === cat));
      b.addEventListener("click", () => { state.category = cat; state.shown = PAGE; renderChips(); renderList(); });
      box.append(b);
    }
  }

  function matches(deal, newIds) {
    if (state.category !== "全部" && deal.category !== state.category) return false;
    if (state.onlyNew && !newIds.has(deal.id)) return false;
    if (state.onlyFree) {
      const text = deal.title + " " + (deal.excerpt || "");
      if (!(deal.price === 0 || /免费|0\s*元|零元|白嫖/.test(text))) return false;
    }
    if (state.q) {
      const hay = [deal.title, deal.excerpt || "", deal.category, deal.channel || ""].join(" ").toLowerCase();
      if (!state.q.split(/\s+/).every((w) => hay.includes(w))) return false;
    }
    return true;
  }

  function link(text, url, cls) {
    const a = el("a", cls, text);
    a.href = safeUrl(url);
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    return a;
  }

  function card(deal, newIds) {
    const li = el("li", "deal" + (newIds.has(deal.id) ? " is-new" : ""));
    const head = el("div", "deal-head");
    if (newIds.has(deal.id)) head.append(el("span", "tag new", "本次新增"));
    head.append(el("span", "tag", deal.category || "其他"));
    if (deal.channel) head.append(el("span", null, deal.channel));
    if (deal.price != null) head.append(el("span", "price", "¥" + deal.price));
    li.append(head);

    const h3 = el("h3");
    h3.append(link(deal.title, deal.url));
    li.append(h3);
    if (deal.excerpt) li.append(el("p", "excerpt", deal.excerpt));

    const foot = el("div", "deal-foot");
    foot.append(link("来源：" + deal.source, deal.source_url || deal.url));
    if (deal.original_url) foot.append(link("原帖", deal.original_url));
    foot.append(el("span", null, "发布 " + beijing(deal.published_at)));
    foot.append(el("span", null, "核对 " + beijing(deal.checked_at)));
    li.append(foot);
    return li;
  }

  function renderList() {
    const { data } = state;
    const newIds = new Set(data.hasPreviousSnapshot ? data.newIds || [] : []);
    const stamp = (d) => String(d.published_at || d.first_seen_at || "");
    const list = data.deals.filter((d) => matches(d, newIds)).sort((a, b) => stamp(b).localeCompare(stamp(a)));
    $("deals").replaceChildren(...list.slice(0, state.shown).map((d) => card(d, newIds)));
    $("empty").hidden = list.length > 0;
    $("more").hidden = list.length <= state.shown;
    $("result-line").textContent = "显示 " + Math.min(state.shown, list.length) + " / " + list.length + " 条，按发布时间从新到旧";
  }

  async function load() {
    try {
      const res = await fetch("./data/deals.json", { cache: "no-cache" });
      state.data = await res.json();
    } catch (e) {
      $("result-line").textContent = "数据加载失败，请稍后刷新。";
      return;
    }
    try {
      const res = await fetch("./data/status.json", { cache: "no-cache" });
      state.status = await res.json();
    } catch { state.status = null; }
    state.data.deals = state.data.deals || [];
    renderMeta();
    renderChips();
    renderList();
  }

  $("search").addEventListener("input", (e) => { state.q = e.target.value.trim().toLowerCase(); state.shown = PAGE; renderList(); });
  $("only-new").addEventListener("change", (e) => { state.onlyNew = e.target.checked; state.shown = PAGE; renderList(); });
  $("only-free").addEventListener("change", (e) => { state.onlyFree = e.target.checked; state.shown = PAGE; renderList(); });
  $("more").addEventListener("click", () => { state.shown += PAGE; renderList(); });
  load();
})();
