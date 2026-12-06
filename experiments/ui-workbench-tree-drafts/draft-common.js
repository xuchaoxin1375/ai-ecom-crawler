/*
 * 工作台任务树改版草稿 · 共用交互
 * 负责原型工具条、搜索、筛选、折叠、选择、多选、菜单和窄屏预览。
 */
(function () {
  const D = window.DEMO;
  const pageKey = (document.body.className.match(/draft-[abc]/) || ["draft-a"])[0];
  const WIDTH_KEY = `ecom.tree-draft.width.${pageKey}`;
  const DENSITY_KEY = `ecom.tree-draft.density.${pageKey}`;
  const state = {
    search: "",
    filter: "all",
    selected: null,
    bulk: false,
    checked: new Set(),
    width: 320,
    density: "standard",
    menuNode: null,
  };

  function $(selector, root) {
    return (root || document).querySelector(selector);
  }

  function $$(selector, root) {
    return Array.from((root || document).querySelectorAll(selector));
  }

  function esc(value) {
    return String(value == null ? "" : value)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#039;");
  }

  function toast(message, tone) {
    let el = $("#proto-toast");
    if (!el) {
      el = document.createElement("div");
      el.id = "proto-toast";
      el.className = "toast";
      el.setAttribute("role", "status");
      document.body.appendChild(el);
    }
    el.innerHTML = `${window.icon(tone === "warning" ? "alert" : "check")}<span>${esc(message)}</span>`;
    el.classList.add("show");
    clearTimeout(toast._timer);
    toast._timer = setTimeout(() => el.classList.remove("show"), 2200);
  }

  function readWidth(defaultWidth) {
    try {
      const stored = Number(localStorage.getItem(WIDTH_KEY));
      if (Number.isFinite(stored) && stored >= 240 && stored <= 420) return stored;
    } catch {
      // 原型在 file:// 或隐私模式下仍应可用。
    }
    return defaultWidth;
  }

  function applyWidth(width, persist) {
    state.width = width;
    document.documentElement.style.setProperty("--tree-width", `${width}px`);
    $$("[data-width-btn]").forEach((button) => {
      const active = Number(button.dataset.widthBtn) === width;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", String(active));
    });
    if (persist) {
      try {
        localStorage.setItem(WIDTH_KEY, String(width));
      } catch {
        // ignore
      }
    }
  }

  function matchesSearch(task) {
    const needle = state.search.trim().toLowerCase();
    if (!needle) return true;
    const haystack = `${task.name} ${task.domain || ""} ${task.path || ""}`.toLowerCase();
    return haystack.includes(needle);
  }

  function matchesFilter(task) {
    switch (state.filter) {
      case "active":
        return ["RUNNING", "QUEUED", "PAUSED", "BUILDING"].includes(task.state);
      case "attention":
        return D.needsAttention(task);
      case "build":
        return Boolean(task.build) || ["BUILDING", "BUILD_READY", "BUILD_FAILED", "ONBOARDING"].includes(task.state);
      default:
        return true;
    }
  }

  function taskVisible(task) {
    return matchesSearch(task) && matchesFilter(task);
  }

  function groupNameMatches(group) {
    const needle = state.search.trim().toLowerCase();
    if (!needle) return false;
    return `${group.name} ${group.path || ""}`.toLowerCase().includes(needle);
  }

  function ancestorGroupNameMatches(task) {
    const needle = state.search.trim().toLowerCase();
    if (!needle) return false;
    let parent = task.parent;
    while (parent) {
      const group = D.byId.get(parent);
      if (group && groupNameMatches(group)) return true;
      parent = group?.parent || null;
    }
    return false;
  }

  function applyVisibility() {
    const panel = $(".tree-panel");
    if (!panel) return;
    const taskRows = $$("[data-task-id]", panel);
    const visibleTasks = new Set();
    const groupVisible = new Set();
    const queryActive = Boolean(state.search.trim()) || state.filter !== "all";

    taskRows.forEach((row) => {
      const task = D.byId.get(row.dataset.taskId);
      if (!task) return;
      let visible = taskVisible(task);
      if (state.search.trim() && ancestorGroupNameMatches(task)) {
        visible = true;
      }
      row.classList.toggle("is-hidden", !visible);
      if (visible) visibleTasks.add(task.id);
    });

    D.nodes
      .filter((node) => node.type === "group")
      .forEach((group) => {
        const descendants = D.descendants(group.id).filter((node) => node.type === "task");
        const ownMatch =
          (!state.search.trim() || groupNameMatches(group)) &&
          (state.filter === "all" || descendants.some(matchesFilter));
        const hasVisible = descendants.some((task) => visibleTasks.has(task.id));
        const visible = hasVisible || ownMatch;
        groupVisible.add(group.id);
        const row = $(`[data-node-id="${group.id}"]`, panel);
        if (row) row.classList.toggle("is-hidden", !visible);
        const item = row ? row.closest(".group-item") : null;
        if (item) {
          item.classList.toggle("is-hidden", !visible);
          item.classList.toggle("query-open", queryActive && visible);
        }
      });

    // 任务在分组内按可见性处理父级，避免父级目录已隐藏但行仍显示。
    taskRows.forEach((row) => {
      const task = D.byId.get(row.dataset.taskId);
      if (!task) return;
      let parent = task.parent;
      let visible = !row.classList.contains("is-hidden");
      while (parent && visible) {
        if (!groupVisible.has(parent)) visible = false;
        parent = D.byId.get(parent)?.parent || null;
      }
      if (!visible) row.classList.add("is-hidden");
    });

    const count = visibleTasks.size;
    const empty = $("#tree-empty");
    if (empty) empty.classList.toggle("is-hidden", count > 0 || !queryActive);
    panel.classList.toggle("is-empty", count === 0 && queryActive);
    const matched = $("[data-match-count]");
    if (matched) {
      matched.textContent = queryActive
        ? `匹配 ${count} 个任务`
        : `${D.nodes.filter((node) => node.type === "task").length} 个任务 · ${D.nodes.filter((node) => node.type === "group").length} 个目录`;
    }
    updateBulkState();
  }

  function setSelected(id, options) {
    state.selected = id;
    $$("[data-node-id]").forEach((el) => {
      const active = el.dataset.nodeId === id;
      el.classList.toggle("is-selected", active);
      if (el.getAttribute("role") === "treeitem") {
        el.setAttribute("aria-selected", String(active));
      }
    });
    const node = D.byId.get(id);
    const inspectorName = $("[data-inspector-name]");
    if (inspectorName) inspectorName.textContent = node ? node.name : "未选择任务";
    if (typeof window.TreeDraft?.onSelect === "function") {
      window.TreeDraft.onSelect(node || null);
    }
    if (options && options.scroll === false) return;
    const el = $(`[data-node-id="${id}"]`);
    if (el && el.scrollIntoView) {
      el.scrollIntoView({ block: "nearest" });
    }
  }

  function toggleGroup(id) {
    const row = $(`[data-node-id="${id}"]`);
    const item = row ? row.closest(".group-item") : null;
    if (!item) return;
    const collapsed = item.classList.toggle("is-collapsed");
    const button = $("[data-toggle-group]", row);
    if (button) button.setAttribute("aria-expanded", String(!collapsed));
    const treeitem = $(".group-row, .group-band", item);
    if (treeitem) treeitem.setAttribute("aria-expanded", String(!collapsed));
  }

  function openMenu(button) {
    const row = button.closest("[data-node-id]");
    if (!row) return;
    const node = D.byId.get(row.dataset.nodeId);
    if (!node) return;
    const rect = button.getBoundingClientRect();
    openMenuFor(node, rect.right, rect.bottom + 2);
  }

  function openMenuFor(node, anchorX, anchorY) {
    state.menuNode = node.id;
    const menu = ensureMenu();
    menu.innerHTML = menuMarkup(node);
    menu.hidden = false;
    const width = 188;
    const left = Math.min(
      Math.max(8, anchorX - width),
      window.innerWidth - width - 8,
    );
    const estimatedHeight = node.type === "group" ? 330 : 400;
    const top =
      anchorY + 4 + estimatedHeight > window.innerHeight
        ? Math.max(8, anchorY - estimatedHeight - 4)
        : anchorY + 4;
    menu.style.left = `${left}px`;
    menu.style.top = `${top}px`;
    menu.querySelector("button")?.focus({ preventScroll: true });
  }

  function closeMenu() {
    const menu = $("#row-menu");
    if (menu) menu.hidden = true;
    state.menuNode = null;
  }

  function ensureMenu() {
    let menu = $("#row-menu");
    if (!menu) {
      menu = document.createElement("div");
      menu.id = "row-menu";
      menu.className = "row-menu";
      menu.hidden = true;
      menu.setAttribute("role", "menu");
      document.body.appendChild(menu);
      menu.addEventListener("click", (event) => {
        const button = event.target.closest("button[data-menu-action]");
        if (!button || button.disabled) return;
        const node = D.byId.get(state.menuNode);
        const action = button.dataset.menuAction;
        closeMenu();
        if (!node) return;
        handleMenuAction(node, action);
      });
    }
    return menu;
  }

  /**
   * 菜单分组参考火车头采集器的右键结构：先运行控制，再编辑，再数据与导出。
   * 分组只作为阅读线索，动作仍复用现有原型提示。
   */
  function menuMarkup(node) {
    const isGroup = node.type === "group";
    const quick = isGroup ? null : D.quickActionOf(node);
    const subtitle = isGroup
      ? `${D.groupStats(node.id).taskCount} 个任务`
      : `${node.domain || "无站点"} · ${D.STATUS[node.state]?.label || "未开始"}`;
    const active = ["RUNNING", "QUEUED", "PAUSING", "CANCELLING"].includes(node.state);
    const paused = node.state === "PAUSED";
    const nonTerminal = active || paused;
    const items = [];
    const label = (text) => `<div class="menu-label">${text}</div>`;
    const item = (action, icon, text, extra = "") =>
      `<button type="button" role="menuitem" data-menu-action="${action}" ${extra}>${window.icon(icon)}<span>${text}</span></button>`;
    if (!isGroup) {
      items.push(label("运行"));
      items.push(item("detail", "external", "打开任务详情"));
      if (quick) {
        items.push(item(quick.kind, quick.icon, esc(quick.label)));
      }
      if (!quick) {
        items.push(
          item(
            "start",
            "play",
            "开始采集",
            nonTerminal ? 'disabled title="当前运行结束后可用"' : "",
          ),
        );
      }
      items.push(
        item(
          paused ? "resume" : "pause",
          paused ? "play" : "pause",
          paused ? "继续运行" : "暂停运行",
          !active && !paused ? 'disabled title="当前没有运行中的采集"' : "",
        ),
      );
      items.push(
        item("cancel", "x-circle", "取消运行", !active ? 'disabled title="当前没有运行中的采集"' : ""),
      );
      items.push(label("编辑"));
      items.push(item("edit", "pencil", "编辑基本信息"));
      items.push(item("move", "move", "移动到…"));
      items.push(item("copy", "copy", "复制任务"));
      items.push(label("数据"));
      items.push(item("export", "download", "导出任务结果"));
      items.push(item("open-data", "folder", "打开数据文件夹"));
      items.push(item("hide", "x-circle", "从最近列表隐藏", active ? 'disabled title="结束后才能隐藏"' : ""));
      items.push(item("cleanup", "trash", "清理数据…", 'class="danger"'));
    } else {
      items.push(label("新建"));
      items.push(item("new-group", "folder", "新建子目录"));
      items.push(item("new-task", "plus", "新建任务"));
      items.push(label("编辑"));
      items.push(item("rename", "pencil", "重命名"));
      items.push(item("move", "move", "移动到…"));
      items.push(item("dissolve", "folder", "解散目录"));
      items.push(label("数据"));
      items.push(item("export", "download", "导出目录结果"));
      items.push(item("open-data", "folder", "打开数据文件夹"));
      items.push(item("cleanup", "trash", "清理目录数据…", 'class="danger"'));
    }
    return `<div class="row-menu-head"><strong>${esc(node.name)}</strong><span>${esc(subtitle)}</span></div>${items.join("")}`;
  }

  function handleMenuAction(node, action) {
    const label = node.name;
    switch (action) {
      case "detail":
        toast(`原型：打开「${label}」的任务详情`);
        break;
      case "start":
        toast(`原型：为「${label}」创建运行（不写入账本）`);
        break;
      case "continue":
        toast(`原型：续采「${label}」`);
        break;
      case "build":
        toast(`原型：打开「${label}」的构建记录`);
        break;
      case "pause":
        toast(`原型：暂停「${label}」的当前运行`);
        break;
      case "resume":
        toast(`原型：继续「${label}」的已暂停运行`);
        break;
      case "cancel":
        toast(`原型：取消「${label}」的当前运行`, "warning");
        break;
      case "export":
        toast(`原型：导出「${label}」的结果`);
        break;
      case "open-data":
        toast(`原型：打开「${label}」的数据文件夹`);
        break;
      case "edit":
        toast(`原型：编辑「${label}」的基本信息`);
        break;
      case "move":
        toast(`原型：打开「${label}」的移动对话框`);
        break;
      case "copy":
        toast(`原型：复制任务「${label}」`);
        break;
      case "hide":
        toast(`原型：从最近列表隐藏「${label}」`);
        break;
      case "cleanup":
        toast(`原型：打开「${label}」的清理数据对话框`, "warning");
        break;
      case "new-group":
        toast(`原型：在「${label}」下新建目录`);
        break;
      case "new-task":
        toast(`原型：在「${label}」下新建任务`);
        break;
      case "rename":
        toast(`原型：重命名「${label}」`);
        break;
      case "dissolve":
        toast(`原型：解散目录「${label}」`, "warning");
        break;
      default:
        break;
    }
  }

  function updateFilterCounts() {
    const tasks = D.nodes.filter((node) => node.type === "task");
    const counts = {
      all: tasks.length,
      active: tasks.filter((task) => ["RUNNING", "QUEUED", "PAUSED", "BUILDING"].includes(task.state)).length,
      attention: tasks.filter(D.needsAttention).length,
      build: tasks.filter((task) => task.build || ["BUILDING", "BUILD_READY", "BUILD_FAILED", "ONBOARDING"].includes(task.state)).length,
    };
    Object.entries(counts).forEach(([key, value]) => {
      $$(`[data-count="${key}"]`).forEach((el) => {
        el.textContent = value;
      });
    });
  }

  function setFilter(filter) {
    state.filter = filter;
    $$("[data-filter]").forEach((button) => {
      const active = button.dataset.filter === filter;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", String(active));
    });
    applyVisibility();
  }

  function setupSearch() {
    const input = $("[data-search]");
    if (!input) return;
    const wrap = input.closest(".search");
    const clear = $(".search-clear", wrap || document);
    input.addEventListener("input", () => {
      state.search = input.value;
      wrap?.classList.toggle("has-value", Boolean(input.value));
      applyVisibility();
    });
    clear?.addEventListener("click", () => {
      input.value = "";
      state.search = "";
      wrap?.classList.remove("has-value");
      input.focus();
      applyVisibility();
    });
    document.addEventListener("keydown", (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        input.focus();
        input.select();
      }
      if (event.key === "Escape") {
        closeMenu();
        if (document.activeElement === input && input.value) {
          clear?.click();
        }
      }
    });
  }

  function setupFilters() {
    $$("[data-filter]").forEach((button) => {
      button.addEventListener("click", () => setFilter(button.dataset.filter));
    });
    updateFilterCounts();
  }

  function setupTreeEvents() {
    document.addEventListener("click", (event) => {
      const toggle = event.target.closest("[data-toggle-group]");
      if (toggle) {
        event.preventDefault();
        event.stopPropagation();
        toggleGroup(toggle.dataset.toggleGroup);
        return;
      }
      const more = event.target.closest("[data-more]");
      if (more) {
        event.preventDefault();
        event.stopPropagation();
        openMenu(more);
        return;
      }
      const action = event.target.closest("[data-action]");
      if (action) {
        event.preventDefault();
        event.stopPropagation();
        const row = action.closest("[data-node-id]");
        if (row) setSelected(row.dataset.nodeId);
        const kind = action.dataset.action;
        toast(
          kind === "build"
            ? "原型：打开构建记录"
            : kind === "continue"
              ? "原型：保留已采数据继续采集"
              : "原型：创建一次新运行（不写入账本）",
        );
        return;
      }
      const select = event.target.closest("[data-select-node]");
      if (select) {
        const row = select.closest("[data-node-id]");
        if (row && !state.bulk) setSelected(row.dataset.nodeId);
        else if (row && state.bulk) {
          const checkbox = $("[data-bulk-check]", row);
          if (checkbox) {
            checkbox.checked = !checkbox.checked;
            checkbox.dispatchEvent(new Event("change", { bubbles: true }));
          }
        }
        return;
      }
      if (!event.target.closest("#row-menu")) closeMenu();
    });

    document.addEventListener("dblclick", (event) => {
      const hit = event.target.closest("[data-select-node]");
      if (!hit) return;
      const row = hit.closest("[data-node-id]");
      if (!row) return;
      const node = D.byId.get(row.dataset.nodeId);
      if (!node) return;
      if (node.type === "group") {
        toggleGroup(node.id);
      } else {
        toast(`原型：双击打开「${node.name}」的任务详情`);
      }
    });

    window.addEventListener("resize", closeMenu);
    window.addEventListener("scroll", closeMenu, true);

    const initial = document.body.dataset.selected;
    if (initial) setSelected(initial, { scroll: false });

    const collapseAll = $("[data-collapse-all]");
    if (collapseAll) {
      collapseAll.addEventListener("click", () => {
        const items = $$(".group-item");
        const anyOpen = items.some((item) => !item.classList.contains("is-collapsed"));
        items.forEach((item) => {
          item.classList.toggle("is-collapsed", anyOpen);
          const row = $(".group-row, .group-band", item);
          const button = row ? $("[data-toggle-group]", row) : null;
          if (button) button.setAttribute("aria-expanded", String(!anyOpen));
          if (row) row.setAttribute("aria-expanded", String(!anyOpen));
        });
        toast(anyOpen ? "已折叠全部目录" : "已展开全部目录");
      });
    }
  }

  function setupBulk() {
    const toggle = $("[data-bulk-toggle]");
    const panel = $(".tree-panel");
    if (!toggle || !panel) return;
    toggle.addEventListener("click", () => {
      state.bulk = !state.bulk;
      panel.classList.toggle("bulk-mode", state.bulk);
      toggle.setAttribute("aria-pressed", String(state.bulk));
      toggle.classList.toggle("active", state.bulk);
      if (!state.bulk) {
        state.checked.clear();
        $$("[data-bulk-check]").forEach((checkbox) => {
          checkbox.checked = false;
          checkbox.indeterminate = false;
        });
      }
      updateBulkState();
      toast(state.bulk ? "已进入多选；勾选目录会选中整棵子树" : "已退出多选");
    });

    document.addEventListener("change", (event) => {
      const checkbox = event.target.closest("[data-bulk-check]");
      if (!checkbox) return;
      const id = checkbox.dataset.bulkCheck;
      const node = D.byId.get(id);
      if (!node) return;
      const ids = node.type === "group" ? D.idsUnder(node.id) : [node.id];
      ids.forEach((taskId) => {
        if (checkbox.checked) state.checked.add(taskId);
        else state.checked.delete(taskId);
      });
      updateBulkState();
    });

    const selectAll = $("[data-select-all]");
    if (selectAll) {
      selectAll.addEventListener("click", () => {
        $$("[data-task-id]").forEach((row) => {
          if (!row.classList.contains("is-hidden")) state.checked.add(row.dataset.taskId);
        });
        $$("[data-bulk-check]").forEach((checkbox) => {
          if (state.checked.has(checkbox.dataset.bulkCheck)) checkbox.checked = true;
        });
        updateBulkState();
      });
    }
    const clear = $("[data-clear-selection]");
    if (clear) {
      clear.addEventListener("click", () => {
        state.checked.clear();
        $$("[data-bulk-check]").forEach((checkbox) => {
          checkbox.checked = false;
          checkbox.indeterminate = false;
        });
        updateBulkState();
      });
    }
    $$("[data-bulk-action]").forEach((button) => {
      button.addEventListener("click", () => {
        const count = state.checked.size;
        toast(
          count
            ? `原型：${button.dataset.bulkAction}（已选 ${count} 个任务）`
            : "先选择至少一个任务",
          count ? undefined : "warning",
        );
      });
    });
  }

  function updateBulkState() {
    const count = state.checked.size;
    const countEl = $("[data-bulk-count]");
    if (countEl) countEl.textContent = count;
    const selectAll = $("[data-select-all]");
    if (selectAll) selectAll.disabled = count > 0 && count >= D.nodes.filter((node) => node.type === "task").length;
    $$("[data-bulk-check]").forEach((checkbox) => {
      const node = D.byId.get(checkbox.dataset.bulkCheck);
      if (!node || node.type !== "group") return;
      const ids = D.idsUnder(node.id);
      const selected = ids.filter((id) => state.checked.has(id)).length;
      checkbox.checked = ids.length > 0 && selected === ids.length;
      checkbox.indeterminate = selected > 0 && selected < ids.length;
    });
  }

  function setupNarrow() {
    const toggle = $("[data-narrow-toggle]");
    const close = $("[data-drawer-close]");
    const open = $("[data-drawer-open]");
    if (toggle) {
      toggle.addEventListener("click", () => {
        const active = document.body.classList.toggle("narrow-preview");
        document.body.classList.remove("drawer-closed");
        toggle.setAttribute("aria-pressed", String(active));
        if (active) toast("窄屏预览：任务目录以抽屉展示；可点关闭或打开");
      });
    }
    close?.addEventListener("click", () => document.body.classList.add("drawer-closed"));
    open?.addEventListener("click", () => document.body.classList.remove("drawer-closed"));
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && document.body.classList.contains("narrow-preview")) {
        document.body.classList.add("drawer-closed");
      }
    });
  }

  function setupWidths() {
    const defaultWidth = Number(document.body.dataset.defaultWidth || 320);
    state.width = readWidth(defaultWidth);
    applyWidth(state.width, false);
    $$("[data-width-btn]").forEach((button) => {
      button.addEventListener("click", () => applyWidth(Number(button.dataset.widthBtn), true));
    });
  }

  function readDensity() {
    try {
      const stored = localStorage.getItem(DENSITY_KEY);
      if (stored === "compact" || stored === "standard") return stored;
    } catch {
      // 存储不可用时保持标准视图。
    }
    return "standard";
  }

  function applyDensity(density, persist) {
    state.density = density === "compact" ? "compact" : "standard";
    document.body.classList.toggle("compact-view", state.density === "compact");
    $$("[data-density]").forEach((button) => {
      const active = button.dataset.density === state.density;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", String(active));
    });
    if (persist) {
      try {
        localStorage.setItem(DENSITY_KEY, state.density);
      } catch {
        // ignore
      }
    }
    closeMenu();
    if (typeof window.TreeDraft?.onDensity === "function") {
      window.TreeDraft.onDensity(state.density);
    }
  }

  function setupDensity() {
    applyDensity(readDensity(), false);
    $$("[data-density]").forEach((button) => {
      button.addEventListener("click", () => {
        if (state.density === button.dataset.density) return;
        applyDensity(button.dataset.density, true);
        toast(
          state.density === "compact"
            ? "已切换到紧凑视图：单行显示状态与数据量"
            : "已切换到标准视图：显示域名、异常与进度",
        );
      });
    });
  }

  function setupInspector() {
    const toggle = $(".inspector-toggle");
    const inspector = $(".inspector");
    if (toggle && inspector) {
      toggle.addEventListener("click", () => {
        const collapsed = inspector.classList.toggle("is-collapsed");
        toggle.setAttribute("aria-expanded", String(!collapsed));
        toggle.setAttribute("aria-label", collapsed ? "展开任务概览" : "折叠任务概览");
      });
    }
  }

  function setupStaticIcons() {
    $$("[data-icon]").forEach((el) => {
      el.innerHTML = window.icon(el.dataset.icon, el.dataset.iconClass || "");
    });
  }

  function init() {
    setupStaticIcons();
    setupWidths();
    setupDensity();
    setupSearch();
    setupFilters();
    setupTreeEvents();
    setupBulk();
    setupNarrow();
    setupInspector();
    setupRail();
    applyVisibility();
    if (typeof window.TreeDraft?.init === "function") window.TreeDraft.init();
  }

  function setupRail() {
    $$(".rail-link").forEach((button) => {
      if (button.classList.contains("active")) return;
      button.addEventListener("click", () => {
        toast(`原型：${button.dataset.label || "该页面"}不在本次任务树改版范围内`);
      });
    });
    $$("[data-proto-action]").forEach((button) => {
      button.addEventListener("click", () => toast(`原型：${button.dataset.protoAction}`));
    });
  }

  window.Draft = {
    state,
    esc,
    toast,
    setSelected,
    applyVisibility,
    applyDensity,
    updateBulkState,
    get selected() {
      return state.selected;
    },
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
