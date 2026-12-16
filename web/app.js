(() => {
  const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
  if (tg) {
    tg.ready();
    tg.expand();
  }

  const state = {
    alerts: [],
    deals: [],
    sources: [],
    categories: [],
    interests: [],
    draftInterests: [],
    maxAlerts: 0,
    activeCategoryFilter: "interests", // "interests" | "all" | "<slug>"
    searchTimer: null,
  };

  const $ = (id) => document.getElementById(id);

  function getAuthHeaders() {
    const headers = { "Content-Type": "application/json" };
    if (tg && tg.initData) {
      headers["X-Telegram-Init-Data"] = tg.initData;
    }
    return headers;
  }

  async function apiFetch(path, options = {}) {
    const resp = await fetch(path, {
      ...options,
      headers: {
        ...getAuthHeaders(),
        ...(options.headers || {}),
      },
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const err = new Error(data.detail || "Erro na requisição.");
      err.status = resp.status;
      throw err;
    }
    return data;
  }

  function showTelegramOnlyScreen() {
    const main = $("mainAppContent");
    const gate = $("telegramOnlyView");
    if (main) main.classList.add("hidden");
    if (gate) gate.classList.remove("hidden");
  }

  function formatBRL(value) {
    if (value === null || value === undefined) return "Preço N/D";
    return Number(value).toLocaleString("pt-BR", {
      style: "currency",
      currency: "BRL",
    });
  }

  function formatTargetBadge(alert) {
    if (alert.min_price !== null && alert.min_price !== undefined) {
      return `Faixa: ${formatBRL(alert.min_price)} - ${formatBRL(alert.max_price)}`;
    }
    return `Alvo: ${formatBRL(alert.max_price)}`;
  }

  function formatShortDate(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    return d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
  }

  function formatRelativeTime(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    const diffMin = Math.max(0, Math.floor((Date.now() - d.getTime()) / 60000));
    if (diffMin < 1) return "agora";
    if (diffMin < 60) return `há ${diffMin} min`;
    const diffH = Math.floor(diffMin / 60);
    if (diffH < 24) return `há ${diffH}h`;
    return formatShortDate(iso);
  }

  function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text ?? "";
    return div.innerHTML;
  }

  function showToast(message) {
    const toast = $("toast");
    toast.textContent = message;
    toast.classList.remove("hidden");
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => toast.classList.add("hidden"), 2600);
  }

  function openExternal(url) {
    if (!url) return;
    if (tg && typeof tg.openLink === "function") {
      tg.openLink(url);
    } else {
      window.open(url, "_blank", "noopener,noreferrer");
    }
  }

  // Navegação entre abas
  function switchTab(tab) {
    const isAlerts = tab === "alerts";
    $("tabAlertsBtn").classList.toggle("active", isAlerts);
    $("tabDealsBtn").classList.toggle("active", !isAlerts);
    $("viewAlerts").classList.toggle("hidden", !isAlerts);
    $("viewDeals").classList.toggle("hidden", isAlerts);
    if (!isAlerts) {
      loadDeals($("dealsSearchInput").value.trim());
    }
  }

  $("tabAlertsBtn").addEventListener("click", () => switchTab("alerts"));
  $("tabDealsBtn").addEventListener("click", () => switchTab("deals"));

  // Modais
  function openModal(id) {
    $(id).classList.remove("hidden");
  }
  function closeModal(id) {
    $(id).classList.add("hidden");
  }

  document.querySelectorAll("[data-close]").forEach((btn) => {
    btn.addEventListener("click", () => closeModal(btn.getAttribute("data-close")));
  });
  document.querySelectorAll(".modal-backdrop").forEach((bg) => {
    bg.addEventListener("click", (e) => {
      if (e.target === bg) bg.classList.add("hidden");
    });
  });

  // Renderização de alertas
  function renderAlerts() {
    const container = $("alertsList");
    const empty = $("alertsEmpty");
    const count = state.alerts.length;
    if (state.maxAlerts > 0) {
      $("alertsSubtitle").textContent = `Você usa ${count} de ${state.maxAlerts} alertas.`;
    } else {
      $("alertsSubtitle").textContent =
        count === 1
          ? "Você tem 1 alerta ativo."
          : `Você tem ${count} alertas ativos.`;
    }

    if (count === 0) {
      container.innerHTML = "";
      empty.classList.remove("hidden");
      return;
    }

    empty.classList.add("hidden");
    container.innerHTML = state.alerts
      .map((alert) => {
        const best = alert.best_week_offer;
        const bestHtml = best
          ? `
            <div class="best-offer-box">
              <div class="best-offer-info">
                <div>Melhor da semana: <span class="best-offer-price">${formatBRL(best.price)}</span></div>
                <div>na ${escapeHtml(best.store || "Loja")} (${formatShortDate(best.notified_at || best.created_at)})</div>
              </div>
              ${
                best.url
                  ? `<a class="offer-btn" href="${escapeHtml(best.url)}" data-open-url="${escapeHtml(best.url)}">🛒 Ver oferta</a>`
                  : ""
              }
            </div>
          `
          : `<div class="best-offer-empty">Aguardando a primeira oferta abaixo do seu alvo...</div>`;

        return `
          <article class="alert-card" data-alert-id="${alert.id}">
            <h2 class="alert-title">${escapeHtml(alert.name)}</h2>
            <div class="alert-meta-row">
              <span class="price-pill">${formatTargetBadge(alert)}</span>
              <span class="keyword-text">palavra-chave: ${escapeHtml(alert.keywords)}</span>
            </div>
            <div class="notice-count">· ${alert.match_count || 0} aviso(s)</div>
            ${bestHtml}
            <div class="alert-actions">
              <button class="action-link" data-action="edit" data-id="${alert.id}">✏️ Mudar preço</button>
              <button class="action-link" data-action="offers" data-id="${alert.id}">📋 ${alert.offers_count || 0} ofertas</button>
              <button class="action-link danger" data-action="delete" data-id="${alert.id}" title="Remover">🗑️</button>
            </div>
          </article>
        `;
      })
      .join("");
  }

  // Renderização de chips de categorias
  function renderCategoryChips() {
    const bar = $("categoryChips");
    if (!bar) return;
    const chips = [];
    if (state.interests.length > 0) {
      chips.push({ key: "interests", label: `⭐ Meus interesses (${state.interests.length})` });
    }
    chips.push({ key: "all", label: "🌐 Tudo" });
    for (const c of state.categories) {
      chips.push({ key: c.slug, label: c.display });
    }

    const effectiveActive =
      state.activeCategoryFilter === "interests" && state.interests.length === 0
        ? "all"
        : state.activeCategoryFilter;

    bar.innerHTML = chips
      .map(
        (ch) => `
        <button class="cat-chip ${ch.key === effectiveActive ? "active" : ""}" data-cat-chip="${escapeHtml(ch.key)}">
          ${escapeHtml(ch.label)}
        </button>
      `
      )
      .join("");
  }

  function renderInterestsModalGrid() {
    const grid = $("interestsGrid");
    if (!grid) return;
    const selectedSet = new Set(state.draftInterests);
    grid.innerHTML = state.categories
      .map((c) => {
        const isSel = selectedSet.has(c.slug);
        return `
          <button type="button" class="interest-option ${isSel ? "selected" : ""}" data-interest-slug="${escapeHtml(c.slug)}">
            <span>${escapeHtml(c.display)}</span>
            <span>${isSel ? "✅" : "⬜"}</span>
          </button>
        `;
      })
      .join("");
  }

  // Renderização de Achadinhos
  function renderDeals() {
    const container = $("dealsList");
    const empty = $("dealsEmpty");
    const count = state.deals.length;
    const filterNote =
      state.activeCategoryFilter === "interests" && state.interests.length > 0
        ? " · filtrado pelos seus interesses"
        : "";
    $("dealsSubtitle").textContent = `${count} oferta(s) nas últimas 48h${filterNote}`;

    if (count === 0) {
      container.innerHTML = "";
      empty.classList.remove("hidden");
      return;
    }

    empty.classList.add("hidden");
    container.innerHTML = state.deals
      .map((deal) => {
        const cleanTitle = escapeHtml(deal.title);
        const rel = formatRelativeTime(deal.created_at);
        const catTag = deal.category_label
          ? `<span class="deal-cat-tag">${escapeHtml(deal.category_label)}</span>`
          : "";
        return `
          <article class="deal-card">
            <p class="deal-title">${cleanTitle}</p>
            <div class="deal-meta-line">
              <span class="deal-price">${formatBRL(deal.price)}</span>
              ${catTag}
            </div>
            <div class="deal-store">🏪 ${escapeHtml(deal.store || "Loja Online")}${rel ? ` · ${rel}` : ""}</div>
            <div class="deal-bottom">
              <button class="mini-outline-btn" data-quick-alert-title="${cleanTitle}" data-quick-alert-price="${deal.price || ""}">🔔 Criar alerta</button>
              ${
                deal.url
                  ? `<a class="offer-btn" href="${escapeHtml(deal.url)}" data-open-url="${escapeHtml(deal.url)}">🛒 Ver produto</a>`
                  : ""
              }
            </div>
          </article>
        `;
      })
      .join("");
  }

  function renderPriceChart(offers) {
    const box = $("priceChartBox");
    const priced = offers.filter((o) => o.price !== null && o.price !== undefined).reverse();
    if (priced.length < 2) {
      box.classList.add("hidden");
      box.innerHTML = "";
      return;
    }

    const prices = priced.map((o) => Number(o.price));
    const minP = Math.min(...prices);
    const maxP = Math.max(...prices);
    const span = Math.max(maxP - minP, 1);

    const width = 320;
    const height = 84;
    const padX = 12;
    const padY = 12;
    const pts = priced.map((o, idx) => {
      const x = padX + (idx / (priced.length - 1)) * (width - padX * 2);
      const y = height - padY - ((Number(o.price) - minP) / span) * (height - padY * 2);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    });

    box.classList.remove("hidden");
    box.innerHTML = `
      <div style="display:flex;justify-content:space-between;font-size:12px;margin-bottom:6px;">
        <span>Menor: <strong style="color:var(--green)">${formatBRL(minP)}</strong></span>
        <span>Maior: <strong>${formatBRL(maxP)}</strong></span>
      </div>
      <svg viewBox="0 0 ${width} ${height}" width="100%" height="78" style="display:block;">
        <polyline fill="none" stroke="var(--accent)" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" points="${pts.join(" ")}" />
      </svg>
    `;
  }

  // Carregamentos da API
  async function loadMe() {
    try {
      const data = await apiFetch("/api/me");
      if (data.user && data.user.mode === "preview") {
        $("previewBanner").classList.remove("hidden");
      }
      state.sources = data.sources || [];
      state.categories = data.categories || [];
      state.interests = data.interests || [];
      state.maxAlerts = Number(data.max_alerts || 0);
      state.activeCategoryFilter = state.interests.length > 0 ? "interests" : "all";
      renderCategoryChips();
      renderSourcesBox();
    } catch (err) {
      if (err.status === 401) {
        showTelegramOnlyScreen();
        return;
      }
      showToast(err.message);
    }
  }

  function renderSourcesBox() {
    const box = $("sourcesStatusBox");
    if (!state.sources.length) {
      box.innerHTML = "<strong>Fontes:</strong> aguardando primeira coleta automática...";
      return;
    }
    const items = state.sources
      .map((s) => {
        if (s.type === "telegram") {
          const st = s.connected
            ? `✅ ${s.channels.join(", ")}`
            : `⚠️ ${escapeHtml(s.last_error || "desconectado")}`;
          return `<div><strong>Canais Telegram:</strong> ${st}</div>`;
        }
        const st = s.last_error
          ? `⚠️ erro`
          : `✅ ${s.last_count} oferta(s)`;
        return `<div><strong>${escapeHtml(s.name)}:</strong> ${st}</div>`;
      })
      .join("");
    box.innerHTML = `<strong>Status das fontes:</strong>${items}`;
  }

  async function loadAlerts() {
    try {
      const data = await apiFetch("/api/alerts");
      state.alerts = data.alerts || [];
      if (data.max_alerts !== undefined) {
        state.maxAlerts = Number(data.max_alerts || 0);
      }
      renderAlerts();
    } catch (err) {
      if (err.status === 401) {
        showTelegramOnlyScreen();
        return;
      }
      showToast(err.message);
    }
  }

  async function loadDeals(query = "") {
    try {
      const params = new URLSearchParams();
      if (query) params.set("q", query);
      const cat = state.activeCategoryFilter;
      if (cat && cat !== "interests") {
        params.set("category", cat);
        params.set("use_interests", "false");
      } else {
        params.set("category", "interests");
        params.set("use_interests", "true");
      }
      const data = await apiFetch(`/api/deals?${params.toString()}`);
      state.deals = data.offers || [];
      if (Array.isArray(data.user_interests)) {
        state.interests = data.user_interests;
      }
      renderCategoryChips();
      renderDeals();
    } catch (err) {
      showToast(err.message);
    }
  }

  // Abrir modal de criar/editar
  function openCreateModal(prefillName = "", prefillPrice = "") {
    $("alertModalTitle").textContent = "Novo alerta";
    $("editAlertId").value = "";
    $("inputName").value = prefillName;
    $("inputMinPrice").value = "";
    $("inputMaxPrice").value = prefillPrice ? String(prefillPrice) : "";
    $("inputKeywords").value = "";
    $("formError").classList.add("hidden");
    openModal("alertModal");
    $("inputName").focus();
  }

  function openEditModal(alertId) {
    const alert = state.alerts.find((a) => a.id === alertId);
    if (!alert) return;
    $("alertModalTitle").textContent = "Editar alerta";
    $("editAlertId").value = String(alert.id);
    $("inputName").value = alert.name || "";
    $("inputMinPrice").value = alert.min_price !== null && alert.min_price !== undefined ? String(alert.min_price) : "";
    $("inputMaxPrice").value = alert.max_price !== null && alert.max_price !== undefined ? String(alert.max_price) : "";
    $("inputKeywords").value = alert.keywords || "";
    $("formError").classList.add("hidden");
    openModal("alertModal");
    $("inputMaxPrice").focus();
  }

  async function openOffersModal(alertId) {
    try {
      const data = await apiFetch(`/api/alerts/${alertId}/offers`);
      const alert = data.alert;
      const offers = data.offers || [];
      $("offersModalTitle").textContent = alert.name;
      $("offersModalSub").textContent = `${formatTargetBadge(alert)} · ${offers.length} oferta(s) registrada(s)`;
      renderPriceChart(offers);

      const list = $("alertOffersList");
      if (!offers.length) {
        list.innerHTML = `<div class="empty-state"><p>Nenhuma oferta registrada para este alerta ainda.</p></div>`;
      } else {
        list.innerHTML = offers
          .map(
            (o) => `
            <div class="history-item">
              <div>
                <div class="history-item-title">${escapeHtml(o.title)}</div>
                <div class="history-item-meta">
                  <strong style="color:var(--green)">${formatBRL(o.price)}</strong> ·
                  ${escapeHtml(o.store || "Loja")} · ${formatShortDate(o.notified_at || o.created_at)}
                </div>
              </div>
              ${
                o.url
                  ? `<a class="offer-btn" href="${escapeHtml(o.url)}" data-open-url="${escapeHtml(o.url)}">Ver</a>`
                  : ""
              }
            </div>
          `
          )
          .join("");
      }
      openModal("offersModal");
    } catch (err) {
      showToast(err.message);
    }
  }

  // Eventos globais
  $("newAlertBtn").addEventListener("click", () => openCreateModal());
  $("helpBtn").addEventListener("click", () => {
    loadMe();
    openModal("helpModal");
  });

  $("interestsBtn").addEventListener("click", () => {
    state.draftInterests = [...state.interests];
    renderInterestsModalGrid();
    openModal("interestsModal");
  });

  $("clearInterestsBtn").addEventListener("click", async () => {
    try {
      const res = await apiFetch("/api/interests", {
        method: "PUT",
        body: JSON.stringify({ categories: [] }),
      });
      state.interests = res.interests || [];
      state.activeCategoryFilter = "all";
      closeModal("interestsModal");
      showToast("Exibindo todas as categorias.");
      await loadDeals($("dealsSearchInput").value.trim());
    } catch (err) {
      showToast(err.message);
    }
  });

  $("saveInterestsBtn").addEventListener("click", async () => {
    try {
      const res = await apiFetch("/api/interests", {
        method: "PUT",
        body: JSON.stringify({ categories: state.draftInterests }),
      });
      state.interests = res.interests || [];
      state.activeCategoryFilter = state.interests.length > 0 ? "interests" : "all";
      closeModal("interestsModal");
      showToast(
        state.interests.length > 0
          ? `Interesses salvos (${state.interests.length})!`
          : "Exibindo todas as categorias."
      );
      await loadDeals($("dealsSearchInput").value.trim());
    } catch (err) {
      showToast(err.message);
    }
  });

  $("refreshDealsBtn").addEventListener("click", async () => {
    const btn = $("refreshDealsBtn");
    btn.classList.add("spinning");
    try {
      const res = await apiFetch("/api/scrape", { method: "POST" });
      if (res.summary && res.summary.throttled) {
        showToast(`Atualizado há pouco! Tente novamente em ${res.summary.retry_after}s.`);
      } else {
        showToast(`Garimpo feito: ${res.summary.new_offers} nova(s) oferta(s)!`);
      }
      await Promise.all([loadDeals($("dealsSearchInput").value.trim()), loadAlerts()]);
    } catch (err) {
      showToast(err.message);
    } finally {
      btn.classList.remove("spinning");
    }
  });

  $("dealsSearchInput").addEventListener("input", (e) => {
    clearTimeout(state.searchTimer);
    const val = e.target.value.trim();
    state.searchTimer = setTimeout(() => loadDeals(val), 250);
  });

  $("alertForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errBox = $("formError");
    errBox.classList.add("hidden");

    const id = $("editAlertId").value;
    const name = $("inputName").value.trim();
    const minRaw = $("inputMinPrice").value.trim();
    const maxRaw = $("inputMaxPrice").value.trim();
    const keywords = $("inputKeywords").value.trim();

    const maxPrice = Number(maxRaw);
    const minPrice = minRaw === "" ? null : Number(minRaw);

    if (!name || Number.isNaN(maxPrice) || maxPrice <= 0) {
      errBox.textContent = "Informe o nome do produto e um preço máximo válido.";
      errBox.classList.remove("hidden");
      return;
    }
    if (minPrice !== null && (Number.isNaN(minPrice) || minPrice > maxPrice)) {
      errBox.textContent = "O preço mínimo não pode ser maior que o preço máximo.";
      errBox.classList.remove("hidden");
      return;
    }

    try {
      if (id) {
        await apiFetch(`/api/alerts/${id}`, {
          method: "PATCH",
          body: JSON.stringify({
            name,
            keywords: keywords || name,
            min_price: minPrice,
            max_price: maxPrice,
            clear_min_price: minPrice === null,
          }),
        });
        showToast("Alerta atualizado!");
      } else {
        const res = await apiFetch("/api/alerts", {
          method: "POST",
          body: JSON.stringify({
            name,
            keywords: keywords || name,
            min_price: minPrice,
            max_price: maxPrice,
          }),
        });
        const extra = res.backfilled ? ` (${res.backfilled} oferta(s) recente(s) encontrada(s)!)` : "";
        showToast(`Alerta criado!${extra}`);
      }
      closeModal("alertModal");
      await loadAlerts();
    } catch (err) {
      errBox.textContent = err.message;
      errBox.classList.remove("hidden");
    }
  });

  document.addEventListener("click", async (e) => {
    const catChip = e.target.closest("[data-cat-chip]");
    if (catChip) {
      state.activeCategoryFilter = catChip.getAttribute("data-cat-chip");
      renderCategoryChips();
      await loadDeals($("dealsSearchInput").value.trim());
      return;
    }

    const intOpt = e.target.closest("[data-interest-slug]");
    if (intOpt) {
      const slug = intOpt.getAttribute("data-interest-slug");
      const idx = state.draftInterests.indexOf(slug);
      if (idx >= 0) {
        state.draftInterests.splice(idx, 1);
      } else {
        state.draftInterests.push(slug);
      }
      renderInterestsModalGrid();
      return;
    }

    const link = e.target.closest("[data-open-url]");
    if (link) {
      e.preventDefault();
      openExternal(link.getAttribute("data-open-url"));
      return;
    }

    const quick = e.target.closest("[data-quick-alert-title]");
    if (quick) {
      openCreateModal(
        quick.getAttribute("data-quick-alert-title").slice(0, 60),
        quick.getAttribute("data-quick-alert-price")
      );
      return;
    }

    const actionBtn = e.target.closest("[data-action]");
    if (!actionBtn) return;
    const action = actionBtn.getAttribute("data-action");
    const id = Number(actionBtn.getAttribute("data-id"));

    if (action === "edit") {
      openEditModal(id);
    } else if (action === "offers") {
      await openOffersModal(id);
    } else if (action === "delete") {
      const ok = window.confirm("Remover este alerta?");
      if (!ok) return;
      try {
        await apiFetch(`/api/alerts/${id}`, { method: "DELETE" });
        showToast("Alerta removido.");
        await loadAlerts();
      } catch (err) {
        showToast(err.message);
      }
    }
  });

  // Inicialização
  loadMe();
  loadAlerts();
})();
