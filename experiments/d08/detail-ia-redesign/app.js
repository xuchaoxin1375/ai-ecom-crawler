const SITE = "greentradingxxl.com";
const RUN_ID = "web-882df4d8a213";
const BUILD_ID = "build-3b21226d9d5d";
const RULE = "greentradingxxl-com--541df53de58697fb-build@2026.11.30-1";

const state = {
  page: "task",
  task: "done",
  run: "completed",
  build: "candidate-failed",
  taskTab: null,
  runTab: "result",
  buildTab: "decision",
  showFailed: false,
  narrow: false,
  notes: false,
};

const PAGE_STATES = {
  task: [
    ["done", "已完成 · 当前交付"],
    ["running", "运行中"],
    ["stale", "结果基于旧规则"],
    ["needs", "待接入"],
  ],
  run: [
    ["completed", "完成 · 当前交付"],
    ["partial", "部分完成"],
    ["failed", "失败"],
    ["running", "运行中"],
  ],
  build: [
    ["running", "运行中"],
    ["approval", "等待审批"],
    ["candidate-failed", "候选未通过"],
    ["succeeded", "候选通过"],
    ["interrupted", "中断"],
  ],
};

function hasPage(page) {
  return Object.prototype.hasOwnProperty.call(PAGE_STATES, page);
}

const TASK_STATES = {
  done: {
    tone: "success",
    taskVersion: "2026.11.30-1",
    taskRule: RULE,
    badges: [["当前交付", "success"]],
    label: "当前交付",
    headline: "结果已完成，并成为当前交付",
    body: "20 件有效商品，0 失败；导出会使用这次交付。任务绑定与站点生效规则一致。",
    primary: ["导出当前交付", "export-task", "primary"],
    secondaries: [
      ["新建运行", "new-run", "secondary"],
      ["查看运行", "open-run", "secondary"],
    ],
    metrics: [
      ["当前交付", RUN_ID, "20 件 · 2026-11-30 14:22"],
      ["最近运行", "完成 · 20 有效", "6 分 16 秒"],
      ["规则对齐", "当前", "任务绑定 = 站点生效"],
    ],
    runs: [
      {
        id: RUN_ID,
        state: "completed",
        meta: "生产 · 2026-11-30 14:16",
        counts: "20 有效 · 0 失败",
        delivery: true,
        label: "当前交付",
        tone: "success",
      },
      {
        id: "web-6c1e09a34b77",
        state: "partial",
        meta: "生产 · 2026-11-29 18:02",
        counts: "14 有效 · 6 失败",
        delivery: false,
        label: "部分完成",
        tone: "warning",
      },
      {
        id: "web-1f0d7b922c04",
        state: "completed",
        meta: "生产 · 2026-11-28 10:31",
        counts: "20 有效 · 0 失败",
        delivery: false,
        label: "历史",
        tone: "neutral",
      },
    ],
    callout: "站点生效规则与任务绑定一致；没有待处理的规则更新。",
    calloutTone: "success",
  },
  running: {
    tone: "",
    taskVersion: "2026.11.30-1",
    taskRule: RULE,
    badges: [["运行中", "info"]],
    label: "运行中",
    headline: "正在采集，已产生 12 件有效商品",
    body: "当前交付仍是上一次运行；本次运行结束后，才会更新交付指针。",
    primary: ["查看当前运行", "open-run", "primary"],
    secondaries: [
      ["暂停运行", "pause-run", "secondary"],
      ["导出当前交付", "export-task", "secondary"],
    ],
    metrics: [
      ["当前交付", "web-6c1e09a34b77", "14 件 · 2026-11-29 18:20"],
      ["本次运行", "运行中 · 12 有效", "已用 3 分 08 秒"],
      ["规则对齐", "当前", "任务绑定 = 站点生效"],
    ],
    runs: [
      {
        id: RUN_ID,
        state: "running",
        meta: "生产 · 2026-11-30 14:16",
        counts: "12 有效 · 1 失败",
        delivery: false,
        label: "运行中",
        tone: "info",
      },
      {
        id: "web-6c1e09a34b77",
        state: "partial",
        meta: "生产 · 2026-11-29 18:02",
        counts: "14 有效 · 6 失败",
        delivery: true,
        label: "当前交付",
        tone: "success",
      },
      {
        id: "web-1f0d7b922c04",
        state: "completed",
        meta: "生产 · 2026-11-28 10:31",
        counts: "20 有效 · 0 失败",
        delivery: false,
        label: "历史",
        tone: "neutral",
      },
    ],
    callout: "运行中的结果会先显示在“数据明细”；导出可以使用部分结果。",
    calloutTone: "",
  },
  stale: {
    tone: "warning",
    taskVersion: "2026.11.29-1",
    taskRule:
      "greentradingxxl-com--541df53de58697fb-build@2026.11.29-1",
    badges: [["结果基于旧规则", "warning"]],
    label: "规则已更新",
    headline: "站点规则已更新，当前结果仍基于旧版本",
    body: "任务绑定 2026.11.29-1，站点生效 2026.11.30-1；需要复跑后再判断新规则是否改善。",
    primary: ["查看差异", "rule-diff", "primary"],
    secondaries: [
      ["复跑任务", "new-run", "secondary"],
      ["导出当前交付", "export-task", "secondary"],
    ],
    metrics: [
      ["当前交付", RUN_ID, "20 件 · 基于 2026.11.29-1"],
      ["站点生效", "2026.11.30-1", "比任务绑定新"],
      ["最近运行", "完成 · 20 有效", "2026-11-30 14:22"],
    ],
    runs: [
      {
        id: RUN_ID,
        state: "completed",
        meta: "生产 · 2026-11-30 14:16",
        counts: "20 有效 · 0 失败",
        delivery: true,
        label: "当前交付",
        tone: "success",
      },
      {
        id: "web-6c1e09a34b77",
        state: "partial",
        meta: "生产 · 2026-11-29 18:02",
        counts: "14 有效 · 6 失败",
        delivery: false,
        label: "旧规则",
        tone: "warning",
      },
    ],
    callout: "",
    calloutTone: "warning",
  },
  needs: {
    tone: "warning",
    taskVersion: null,
    taskRule: null,
    badges: [["待接入", "warning"]],
    label: "待接入",
    headline: "还没有可执行规则，先完成一次构建",
    body: "站点尚未绑定规则版本；构建会读取站点入口、生成规则并做有界验证，失败会保留原因。",
    primary: ["接入并生成规则", "start-build", "primary"],
    secondaries: [
      ["查看构建记录", "open-builds", "secondary"],
      ["查看任务配置", "task-config", "secondary"],
    ],
    metrics: [
      ["当前交付", "—", "还没有生产运行"],
      ["最近运行", "未开始", "—"],
      ["规则对齐", "未绑定", "需要构建"],
    ],
    runs: [],
    callout: "待接入不是失败；构建完成并激活候选后，任务才进入可采状态。",
    calloutTone: "warning",
  },
};

const RUN_ROWS = [
  {
    name: "Kelim Teppich 120x180",
    price: "€89.00",
    desc: "手工编织羊毛地毯，天然染料，适合客厅与卧室。",
    shop: "greentradingxxl.com",
  },
  {
    name: "Wollteppich 160x230",
    price: "€149.00",
    desc: "高密度羊毛地毯，柔软耐磨，支持机洗。",
    shop: "greentradingxxl.com",
  },
  {
    name: "Kissenbezug Leinen",
    price: "€24.50",
    desc: "亚麻抱枕套，隐形拉链，40x40 cm。",
    shop: "greentradingxxl.com",
  },
  {
    name: "Tischläufer Natur",
    price: "€19.90",
    desc: "天然亚麻桌旗，适合日常餐桌布置。",
    shop: "greentradingxxl.com",
  },
  {
    name: "Aufbewahrungskorb",
    price: "€32.00",
    desc: "手工编织收纳篮，可折叠，适合衣物与玩具。",
    shop: "greentradingxxl.com",
  },
];

const RUN_STATES = {
  completed: {
    tone: "success",
    badges: [
      ["已完成", "success"],
      ["完成", "success"],
      ["当前交付", "success"],
    ],
    headline: "结果完成，可以交付",
    body: "20 件有效商品，0 失败，0 排除；当前交付就是这次运行。",
    primary: ["导出 ZIP", "export-run", "primary"],
    secondaries: [
      ["查看任务详情", "open-task", "secondary"],
      ["查看验收", "run-accept", "secondary"],
    ],
    metrics: [
      ["有效商品", "20", "全部 EUR"],
      ["失败／排除", "0 / 0", "无失败项"],
      ["覆盖", "完整", "自然结束"],
      ["质量异常", "0", "无待处理反馈"],
    ],
    notice: null,
    tableSummary: "20 件有效商品",
    tableNote: "全部 EUR · 描述完整 · 主图已归档",
    tableRows: RUN_ROWS,
    quality: [],
    empty: null,
    tab: "result",
  },
  partial: {
    tone: "warning",
    badges: [
      ["已完成", "success"],
      ["部分完成", "warning"],
      ["非当前交付", "neutral"],
    ],
    headline: "结果不完整，还有 6 个失败项",
    body: "14 件有效，6 失败；停止原因：达到最大商品数。建议先看失败类型，再决定续采或修复。",
    primary: ["查看失败项", "failed-items", "primary"],
    secondaries: [
      ["续采此运行", "continue-run", "secondary"],
      ["导出部分结果", "export-run", "secondary"],
    ],
    metrics: [
      ["有效商品", "14", "部分结果"],
      ["失败／排除", "6 / 0", "需查看类型"],
      ["覆盖", "部分", "达到最大商品数"],
      ["质量异常", "2", "价格与描述"],
    ],
    notice: {
      tone: "warning",
      text: "结果不完整：6 个失败项；导出只包含当前有效结果。",
      actions: [],
    },
    tableSummary: "14 件有效商品",
    tableNote: "部分结果 · 6 个失败项另列",
    tableRows: RUN_ROWS.slice(0, 3),
    failedRows: [
      ["/produkt/kelim-teppich-140x200", "列表页", "价格缺失", "2"],
      ["/produkt/wollteppich-200x300", "列表页", "价格缺失", "2"],
      ["/produkt/kissenbezug-40x40", "详情页", "描述超时", "1"],
    ],
    quality: [
      ["价格缺失", "2 个样本在列表页没有价格；建议检查价格选择器。", "warning"],
      ["描述偏短", "1 个样本描述少于 200 字符；可能是详情页结构差异。", "warning"],
    ],
    empty: null,
    tab: "result",
  },
  failed: {
    tone: "danger",
    badges: [
      ["已完成", "success"],
      ["失败", "danger"],
      ["非当前交付", "neutral"],
    ],
    headline: "没有产出可用结果",
    body: "停止于访问被拒绝（HTTP 403）；已保留 4 个失败项和停止证据。",
    primary: ["查看失败项", "failed-items", "primary"],
    secondaries: [
      ["记录结果问题", "feedback", "secondary"],
      ["新建运行", "new-run", "secondary"],
    ],
    metrics: [
      ["有效商品", "0", "没有可用结果"],
      ["失败／排除", "4 / 0", "访问被拒绝"],
      ["覆盖", "未知", "未进入列表页"],
      ["质量异常", "0", "无商品可验收"],
    ],
    notice: {
      tone: "danger",
      text: "运行失败：访问被拒绝（HTTP 403）。先看失败项和停止证据，再决定重试或修复规则。",
      actions: [["查看日志", "more"]],
    },
    tableSummary: "没有有效商品",
    tableNote: "失败项保留在结果页",
    tableRows: [],
    failedRows: [
      ["/", "首页", "HTTP 403 · 访问被拒绝", "2"],
      ["/produkt/", "列表页", "HTTP 403 · 访问被拒绝", "2"],
      ["/produkt/kelim-teppich", "详情页", "未进入页面", "1"],
      ["/produkt/wollteppich", "详情页", "未进入页面", "1"],
    ],
    quality: [
      ["访问被拒绝", "列表页返回 HTTP 403；出口和浏览器指纹可能被拦截。", "danger"],
      ["未进入详情页", "没有产生商品样本，无法判断字段缺失。", "warning"],
    ],
    empty: "这次运行没有有效商品。请查看失败项，或记录问题后新建运行。",
    tab: "result",
  },
  running: {
    tone: "",
    badges: [
      ["运行中", "info"],
      ["商品采集", "neutral"],
      ["非当前交付", "neutral"],
    ],
    headline: "正在采集，已产生 12 件有效商品",
    body: "最近一次请求 2 秒前；数据每 3 秒更新，已产生结果可以先导出。",
    primary: ["暂停运行", "pause-run", "primary"],
    secondaries: [
      ["查看任务详情", "open-task", "secondary"],
      ["导出部分结果", "export-run", "secondary"],
    ],
    metrics: [
      ["有效商品", "12", "实时更新"],
      ["失败／排除", "1 / 0", "可继续观察"],
      ["覆盖", "进行中", "已用 3 分 08 秒"],
      ["质量异常", "1", "结束后再验收"],
    ],
    notice: {
      tone: "info",
      text: "实时更新中；已产生的结果可以先行导出，运行结束后再验收。",
      actions: [["暂停运行", "pause-run"]],
    },
    tableSummary: "12 件有效商品",
    tableNote: "实时更新 · 最近 3 秒",
    tableRows: RUN_ROWS.slice(0, 3),
    quality: [
      ["暂不验收", "运行中只做观察；结束后再记录质量问题和结果验收。", "info"],
    ],
    empty: null,
    tab: "result",
  },
};

const BUILD_STATES = {
  running: {
    tone: "",
    badges: [
      ["运行中", "info"],
      ["方案构建", "neutral"],
    ],
    headline: "正在验证 listing 页",
    body: "Agent 已完成规则生成，主机正在跑 6 个样本；已用时 68 秒。",
    primary: ["暂停构建", "pause-build", "primary"],
    secondaries: [
      ["查看活动", "build-process", "secondary"],
      ["构建事实", "build-facts", "secondary"],
    ],
    metrics: [
      ["状态", "运行中", "验证阶段"],
      ["自动修复", "0 / 1", "尚未触发"],
      ["候选", "尚未产生", "等待验证"],
    ],
    approval: null,
    candidate: {
      summary: "候选规则尚未产生；构建结束后再判断是否可激活。",
      version: "—",
      versionHint: "等待构建完成",
      validation: "等待中",
      validationHint: "主机验证尚未开始",
      source: "站点入口",
      sourceHint: "从首页重新分析",
      blocked: "",
      actions: [["查看活动", "build-process", "primary"]],
    },
    feedback: [],
    tab: "process",
  },
  approval: {
    tone: "warning",
    badges: [
      ["运行中", "info"],
      ["等待审批", "warning"],
      ["方案构建", "neutral"],
    ],
    headline: "构建在等待你的决定",
    body: "Agent 请求安装依赖 playwright；批准后会继续执行，拒绝会按拒绝结果继续或结束。",
    primary: ["处理审批", "focus-approval", "primary"],
    secondaries: [
      ["暂停构建", "pause-build", "secondary"],
      ["查看活动", "build-process", "secondary"],
    ],
    metrics: [
      ["状态", "等待审批", "不会自动继续"],
      ["待处理", "2 项", "依赖 + 权限"],
      ["候选", "尚未产生", "审批后继续"],
    ],
    approval: {
      title: "构建等待审批",
      body: "构建会话在等待你的决定；处理结果会写回本次构建记录。",
      items: [
        {
          title: "依赖安装",
          detail: "playwright @ 1.49.0",
          reason: "用于验证动态加载的 listing 页；批准一次只在本次构建生效。",
        },
        {
          title: "权限请求",
          detail: "browser.navigate",
          reason: "访问站点公开页面；不会读取本机文件或凭据。",
        },
      ],
    },
    candidate: {
      summary: "审批处理后会继续执行；候选尚未产生。",
      version: "—",
      versionHint: "等待审批",
      validation: "等待中",
      validationHint: "审批后继续",
      source: "站点入口",
      sourceHint: "从首页重新分析",
      blocked: "",
      actions: [["处理审批", "focus-approval", "primary"]],
    },
    feedback: [],
    tab: "decision",
  },
  "candidate-failed": {
    tone: "warning",
    badges: [
      ["已结束", "neutral"],
      ["候选未通过", "warning"],
      ["方案构建", "neutral"],
    ],
    headline: "构建完成，但候选验证失败",
    body: "候选规则在 listing 页回归失败：2/6 样本缺价格。站点现有规则继续生效。",
    primary: ["继续修复", "repair-candidate", "primary"],
    secondaries: [
      ["查看证据", "build-evidence", "secondary"],
    ],
    metrics: [
      ["状态", "已结束", "候选未激活"],
      ["验证", "未通过", "4 / 6 样本"],
      ["候选", "2026.11.30-1", "等待修复"],
    ],
    approval: null,
    candidate: {
      summary: "候选规则已生成并安装到候选账本，但回归验证未通过，不能激活。",
      version: "2026.11.30-1",
      versionHint: "候选 · 未激活",
      validation: "未通过",
      validationHint: "4 / 6 样本通过",
      source: "站点入口",
      sourceHint: "首页 + 2 个 listing 页",
      blocked:
        "阻断原因：2 个 listing 页样本缺价格；先修复价格选择器，再重新验证。",
      actions: [
        ["继续修复", "repair-candidate", "primary"],
        ["重新构建", "rebuild-build", "secondary"],
        ["查看证据", "build-evidence", "secondary"],
      ],
    },
    feedback: [
      {
        id: "fb-9a2c",
        task: "web-6c1e09a34b77",
        status: "待复跑",
        text: "德国站列表页有 6 个商品缺价格，希望修复后复跑并逐条验收。",
      },
      {
        id: "fb-71e0",
        task: "web-1f0d7b922c04",
        status: "待复跑",
        text: "描述偶尔只剩标题；请检查详情页描述选择器。",
      },
    ],
    tab: "decision",
  },
  succeeded: {
    tone: "success",
    badges: [
      ["已结束", "neutral"],
      ["成功", "success"],
      ["方案构建", "neutral"],
    ],
    headline: "候选验证通过，可以激活",
    body: "6/6 样本通过，字段变更 3 项；激活后会成为站点生效规则。",
    primary: ["激活候选", "activate-candidate", "primary"],
    secondaries: [
      ["查看证据", "build-evidence", "secondary"],
      ["查看任务", "open-task", "secondary"],
    ],
    metrics: [
      ["状态", "已结束", "候选已安装"],
      ["验证", "通过", "6 / 6 样本"],
      ["候选", "2026.11.30-1", "待激活"],
    ],
    approval: null,
    candidate: {
      summary: "候选规则通过主机验证；激活后站点后续新建运行会使用该版本。",
      version: "2026.11.30-1",
      versionHint: "候选 · 待激活",
      validation: "通过",
      validationHint: "6 / 6 样本通过",
      source: "站点入口",
      sourceHint: "首页 + 2 个 listing 页",
      blocked: "",
      actions: [
        ["激活候选", "activate-candidate", "primary"],
        ["查看证据", "build-evidence", "secondary"],
      ],
    },
    feedback: [],
    tab: "decision",
  },
  interrupted: {
    tone: "warning",
    badges: [
      ["已结束", "neutral"],
      ["中断", "warning"],
      ["方案构建", "neutral"],
    ],
    headline: "构建中断，会话和工作区已保留",
    body: "可以从原会话继续，不会创建新的 build；也可以重新构建。",
    primary: ["继续原会话", "continue-build", "primary"],
    secondaries: [
      ["重新构建", "rebuild-build", "secondary"],
      ["查看活动", "build-process", "secondary"],
    ],
    metrics: [
      ["状态", "已结束", "中断"],
      ["验证", "未完成", "没有候选"],
      ["候选", "—", "无"],
    ],
    approval: null,
    candidate: {
      summary: "本次构建没有产生候选；可以继续原会话，或按原参数重新构建。",
      version: "—",
      versionHint: "没有候选",
      validation: "未完成",
      validationHint: "构建中断",
      source: "站点入口",
      sourceHint: "会话和工作区已保留",
      blocked: "",
      actions: [
        ["继续原会话", "continue-build", "primary"],
        ["重新构建", "rebuild-build", "secondary"],
      ],
    },
    feedback: [],
    tab: "decision",
  },
};

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => {
    return {
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[char];
  });
}

function badge(text, tone = "neutral") {
  return `<span class="badge ${tone}">${esc(text)}</span>`;
}

function button(label, action, variant = "secondary", attrs = "") {
  return `<button class="button ${variant}" type="button" data-action="${action}" ${attrs}>${label}</button>`;
}

function metric(label, value, hint = "") {
  return `<div class="metric">
    <div class="metric-label">${esc(label)}</div>
    <div class="metric-value">${esc(value)}</div>
    ${hint ? `<div class="metric-hint">${esc(hint)}</div>` : ""}
  </div>`;
}

function note(text) {
  return `<p class="design-note"><strong>设计说明：</strong>${text}</p>`;
}

function fact(label, value) {
  return `<div class="fact"><dt>${esc(label)}</dt><dd>${value}</dd></div>`;
}

function configItem(label, value) {
  return `<div class="config-item"><dt>${esc(label)}</dt><dd>${esc(value)}</dd></div>`;
}

function renderTabs(scope, tabs, active, label) {
  return `<div class="tabs" role="tablist" aria-label="${esc(label)}">
    ${tabs
      .map(
        ([value, text, count]) => `<button
          class="tab"
          type="button"
          role="tab"
          id="${scope}-tab-${value}"
          data-tab="${value}"
          aria-selected="${value === active}"
          aria-controls="${scope}-panel-${value}"
          tabindex="${value === active ? 0 : -1}"
        >${text}${count ? `<span class="count">${esc(count)}</span>` : ""}</button>`,
      )
      .join("")}
  </div>`;
}

function renderTaskRun(run) {
  return `<li>
    <a class="run-row" href="#" data-page="run" data-run-state="${run.state}">
      <div>
        <div class="run-id">${esc(run.id)}</div>
        <div class="run-meta">${esc(run.meta)}</div>
      </div>
      <div class="run-counts">${esc(run.counts)}</div>
      <div>${run.delivery ? badge("当前交付", "success") : badge(run.label, run.tone)}</div>
    </a>
  </li>`;
}

function renderTask() {
  const data = TASK_STATES[state.task];
  const runList = data.runs.length
    ? data.runs.map(renderTaskRun).join("")
    : `<li><div class="empty">还没有生产运行。完成构建并激活候选后，可以开始第一次采集。</div></li>`;

  return `<div class="page-head">
    <a class="back" href="#" data-action="back">← 返回任务工作台</a>
    <div class="head-row">
      <div class="head-main">
        <p class="eyebrow">任务详情</p>
        <div class="title-row">
          <h1>${SITE}</h1>
          ${badge("正式采集", "success")}
          ${data.taskVersion ? badge(`任务版本 ${data.taskVersion}`, "neutral") : badge("未绑定规则", "warning")}
          ${data.badges.map(([text, tone]) => badge(text, tone)).join("")}
        </div>
        <p class="subtitle">德国站 / 家居纺织 · DE · de-DE · EUR · 商品采集</p>
        <p class="meta">
          <span>站点 ${SITE}</span>
          <span>入口 https://${SITE}/</span>
          <span>更新 2026-11-30 14:22</span>
        </p>
      </div>
      <div class="head-actions">
        ${button(...data.primary)}
        ${data.secondaries.map((item) => button(...item)).join("")}
        <button class="icon-button" type="button" data-action="refresh" aria-label="刷新任务详情">↻</button>
      </div>
    </div>
    ${note("首屏只回答三件事：这个任务能不能采、最近交付是什么、下一步做什么。配置和 Agent 摘要下沉到 L2/L3。")}
  </div>

  <section class="decision-card ${data.tone}">
    <div>
      <p class="decision-label">${esc(data.label)}</p>
      <h2>${esc(data.headline)}</h2>
      <p>${esc(data.body)}</p>
    </div>
    <div class="decision-metrics">
      ${data.metrics.map(([label, value, hint]) => metric(label, value, hint)).join("")}
    </div>
  </section>

  <div class="grid-2">
    <section class="card">
      <div class="card-head">
        <div><h2>最近运行</h2><p>生产运行与当前交付；样本验证收在规则侧。</p></div>
        <a href="#" data-page="run" data-run-state="completed">全部运行</a>
      </div>
      <ul class="run-list">${runList}</ul>
    </section>

    <section class="card">
      <div class="card-head">
        <div><h2>规则与就绪</h2><p>任务绑定版本与站点生效版本。</p></div>
        <a href="#" data-action="rule-drawer">规则与修复</a>
      </div>
      <dl class="facts">
        ${fact("任务绑定", data.taskRule ? `<span class="mono">${data.taskRule}</span>` : "未绑定规则")}
        ${fact("站点生效", `<span class="mono">${data.taskVersion ? "2026.11.30-1" : "—"}</span>`)}
        ${fact("规则来源", data.taskVersion ? `<a href="#" data-page="build" data-build-state="succeeded">${BUILD_ID}</a>` : "—")}
        ${fact("最近样本", data.taskVersion ? "2026-11-30 13:58 · 1 件 · 通过" : "—")}
      </dl>
      ${data.callout ? `<div class="notice ${data.calloutTone || ""}" style="margin: 0 16px 14px">${esc(data.callout)}</div>` : ""}
    </section>
  </div>

  <section class="card">
    <details class="disclosure">
      <summary>任务配置与来源 <span>15 项 · 按需展开</span></summary>
      <div class="disclosure-body">
        <dl class="config-grid">
          ${configItem("站点", SITE)}
          ${configItem("入口", `https://${SITE}/`)}
          ${configItem("任务类型", "商品采集")}
          ${configItem("市场 / 国家 / 语言", "DE · DE · de-DE")}
          ${configItem("品类", "家居纺织")}
          ${configItem("分组来源", "德国站 2026-11")}
          ${configItem("规则版本", data.taskVersion || "未绑定")}
          ${configItem("任务规则状态", data.taskVersion ? "生效" : "未登记")}
          ${configItem("站点规则状态", data.taskVersion ? "可采" : "待接入")}
          ${configItem("最大 URL", "2,065 条")}
          ${configItem("最大商品", "不限")}
          ${configItem("最大时长", "600 秒")}
          ${configItem("最大尝试", "2")}
          ${configItem("代理", "已配置")}
          ${configItem("备注", "德国站 20 件样本已验收")}
        </dl>
      </div>
    </details>

    <details class="disclosure">
      <summary>样本验证与 Agent 摘要 <span>规则侧证据 · 按需查看</span></summary>
      <div class="disclosure-body">
        <div class="notice">
          最近样本 1 件通过；完整思考、工具调用和时间线在
          <a href="#" data-page="build" data-build-state="succeeded">构建详情</a>。
        </div>
        <ol class="timeline" style="margin-top: 10px">
          <li><time>13:58</time><span class="node">✓</span><span><strong>样本验证通过</strong> · 1 件商品，价格、描述和主图完整。</span></li>
          <li><time>13:57</time><span class="node">↻</span><span><strong>读取商品页</strong> · 使用任务绑定规则 2026.11.30-1。</span></li>
          <li><time>13:56</time><span class="node">…</span><span><strong>准备样本</strong> · 从当前交付中选择 1 个商品页。</span></li>
        </ol>
      </div>
    </details>
  </section>`;
}

function runNotice(data) {
  if (!data.notice) return "";
  const actions = (data.notice.actions || [])
    .map(([label, action]) => button(label, action, "secondary"))
    .join("");
  return `<div class="notice ${data.notice.tone}">
    <span><strong>${data.notice.tone === "danger" ? "需要处理" : "提示"}：</strong>${esc(data.notice.text)}</span>
    ${actions ? `<span class="notice-actions">${actions}</span>` : ""}
  </div>`;
}

function renderRunTable(data) {
  if (!data.tableRows.length) {
    return `<div class="empty">${esc(data.empty || "没有有效商品。")}</div>`;
  }
  return `<div class="table-wrap">
    <table>
      <thead>
        <tr><th>图片</th><th>商品</th><th>价格</th><th>描述</th><th>来源</th></tr>
      </thead>
      <tbody>
        ${data.tableRows
          .map(
            (row) => `<tr>
              <td><span class="thumb" aria-label="商品缩略图"></span></td>
              <td><strong>${esc(row.name)}</strong></td>
              <td>${esc(row.price)}</td>
              <td class="wrap">${esc(row.desc)}</td>
              <td>${esc(row.shop)}</td>
            </tr>`,
          )
          .join("")}
      </tbody>
    </table>
  </div>`;
}

function renderFailedRows(data) {
  if (!data.failedRows || (!state.showFailed && data.tableRows.length)) return "";
  return `<section class="card">
    <div class="card-head">
      <div><h2>失败项</h2><p>失败阶段、原因和尝试次数；修复或续采前先看类型。</p></div>
      ${badge(`${data.failedRows.length} 项`, "warning")}
    </div>
    <div class="table-wrap">
      <table>
        <thead><tr><th>URL</th><th>阶段</th><th>原因</th><th>尝试</th></tr></thead>
        <tbody>
          ${data.failedRows
            .map(
              ([url, stage, reason, attempts]) => `<tr>
                <td class="mono">${esc(url)}</td>
                <td>${esc(stage)}</td>
                <td>${esc(reason)}</td>
                <td>${esc(attempts)}</td>
              </tr>`,
            )
            .join("")}
        </tbody>
      </table>
    </div>
  </section>`;
}

function renderRunResult() {
  const data = RUN_STATES[state.run];
  return `<section class="card">
    <div class="toolbar">
      <strong>${esc(data.tableSummary)}</strong>
      <span>·</span>
      <span>${esc(data.tableNote)}</span>
      <span class="spacer"></span>
      <button type="button" data-action="fullscreen">全屏</button>
      <button type="button" data-action="preview-settings">预览设置</button>
    </div>
    ${renderRunTable(data)}
  </section>
  ${renderFailedRows(data)}
  ${note("结果页签是默认层：运营先看采到了什么；失败项在结果内展开，验收不在这里重复。")}`;
}

function renderRunAccept() {
  const data = RUN_STATES[state.run];
  const quality = data.quality.length
    ? data.quality
        .map(
          ([title, text, tone]) => `<li class="feedback-item">
            ${badge(title, tone)}
            <p>${esc(text)}</p>
          </li>`,
        )
        .join("")
    : `<li class="feedback-item"><p>还没有质量异常；结果可以直接进入交付。</p></li>`;

  return `<section class="card">
    <div class="card-head">
      <div><h2>结果验收</h2><p>结果能不能用、哪里缺；反馈和复跑从这里进入。</p></div>
      <span>${data.quality.length ? badge(`${data.quality.length} 个异常`, "warning") : badge("无异常", "success")}</span>
    </div>
    <div class="card-body">
      <div class="notice ${data.quality.length ? "" : "success"}">
        ${data.quality.length ? "先看异常样本，再决定记录问题、续采还是修复规则。" : "质量异常为 0；导出后即可交付。"}
      </div>
      <ul class="feedback-list" style="margin-top: 12px">${quality}</ul>
      <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:14px">
        ${button("记录结果问题", "feedback", "primary")}
        ${button("创建复跑", "new-run", "secondary")}
      </div>
    </div>
  </section>
  ${note("验收层只放判断和反馈；请求日志、trace 和构建过程不在这里。")}`;
}

function renderRunDiagnose() {
  const data = RUN_STATES[state.run];
  return `<div class="diagnosis-grid">
    <details class="diagnosis-card" open>
      <summary>运行分析 <span>产出、失败构成、请求与预算</span></summary>
      <div class="diagnosis-body">
        <div class="bars">
          <div class="bar-row"><span>有效</span><span class="bar-track"><span class="bar-fill success" style="width: ${data.metrics[0][1] === "0" ? "0" : "82"}%"></span></span><span>${esc(data.metrics[0][1])}</span></div>
          <div class="bar-row"><span>失败</span><span class="bar-track"><span class="bar-fill warning" style="width: ${data.metrics[1][1].startsWith("0") ? "0" : "24"}%"></span></span><span>${esc(data.metrics[1][1].split(" / ")[0])}</span></div>
          <div class="bar-row"><span>请求</span><span class="bar-track"><span class="bar-fill" style="width: 68%"></span></span><span>186</span></div>
          <div class="bar-row"><span>重试</span><span class="bar-track"><span class="bar-fill warning" style="width: 12%"></span></span><span>7</span></div>
        </div>
        <p class="meta" style="margin-top: 10px">诊断数据，仅用于判断慢在哪里；不进入交付。</p>
      </div>
    </details>

    <details class="diagnosis-card">
      <summary>请求日志 <span>逐请求时间、状态、引擎和耗时</span></summary>
      <div class="diagnosis-body">
        <div class="table-wrap">
          <table>
            <thead><tr><th>时间</th><th>状态</th><th>引擎</th><th>URL</th><th>耗时</th></tr></thead>
            <tbody>
              <tr><td>14:21:48</td><td>200</td><td>scrapling</td><td>/produkt/kelim-teppich</td><td>1.2s</td></tr>
              <tr><td>14:21:46</td><td>200</td><td>scrapling</td><td>/produkt/wollteppich</td><td>0.9s</td></tr>
              <tr><td>14:21:41</td><td>403</td><td>patchright</td><td>/produkt/kissenbezug</td><td>4.8s</td></tr>
            </tbody>
          </table>
        </div>
      </div>
    </details>

    <details class="diagnosis-card">
      <summary>技术明细 <span>规则、构建来源、时间与清理标记</span></summary>
      <div class="diagnosis-body">
        <dl class="facts" style="padding: 0">
          ${fact("运行编号", `<span class="mono">${RUN_ID}</span>`)}
          ${fact("结果规则", `<span class="mono">${RULE}</span>`)}
          ${fact("站点当前规则", `<span class="mono">2026.11.30-1</span> · 与结果一致`)}
          ${fact("构建来源", `<a href="#" data-page="build" data-build-state="candidate-failed">${BUILD_ID}</a> · 该运行不调用模型`)}
          ${fact("市场", "DE · EUR")}
          ${fact("创建 / 结束", "2026-11-30 14:16 / 14:22")}
          ${fact("更新方式", "已结束")}
        </dl>
        ${note("构建来源只保留一行；完整 Agent 活动在构建详情，不把时间线嵌进运行详情。")}
      </div>
    </details>
  </div>`;
}

function renderRunTab(tab) {
  if (tab === "accept") return renderRunAccept();
  if (tab === "diagnose") return renderRunDiagnose();
  return renderRunResult();
}

function renderRun() {
  const data = RUN_STATES[state.run];
  const tab = state.runTab || data.tab || "result";
  const primary =
    data.primary[1] === "failed-items" && state.showFailed
      ? ["收起失败项", "failed-items", "primary"]
      : data.primary;
  return `<div class="page-head">
    <a class="back" href="#" data-action="back">← 返回运行记录</a>
    <div class="head-row">
      <div class="head-main">
        <p class="eyebrow">运行详情</p>
        <div class="title-row">
          <h1>${SITE}</h1>
          ${data.badges.map(([text, tone]) => badge(text, tone)).join("")}
          ${badge("商品采集", "neutral")}
        </div>
        <p class="subtitle">${esc(data.headline)}</p>
        <p class="meta">
          <span>运行 <span class="mono">${RUN_ID}</span></span>
          <span>规则 <span class="mono">${RULE}</span></span>
          <span>更新 2026-11-30 14:22</span>
        </p>
      </div>
      <div class="head-actions">
        ${button(...primary)}
        ${data.secondaries.map((item) => button(...item)).join("")}
        ${button("更多", "more", "secondary")}
        <button class="icon-button" type="button" data-action="refresh" aria-label="刷新运行详情">↻</button>
      </div>
    </div>
    ${note("运行结论和下一步合并到首屏；构建来源只留一行，不再单独占一段。")}
  </div>

  <section class="decision-card ${data.tone}">
    <div>
      <p class="decision-label">运行结论</p>
      <h2>${esc(data.headline)}</h2>
      <p>${esc(data.body)}</p>
    </div>
    <div class="decision-metrics">
      ${data.metrics.map(([label, value, hint]) => metric(label, value, hint)).join("")}
    </div>
  </section>

  ${runNotice(data)}
  ${renderTabs("run", [
    ["result", "结果", data.metrics[0][1] !== "0" ? data.metrics[0][1] : ""],
    ["accept", "验收", data.quality.length ? String(data.quality.length) : ""],
    ["diagnose", "诊断", ""],
  ], tab, "运行视图")}
  <section class="tab-panel" role="tabpanel" id="run-panel-${tab}" aria-labelledby="run-tab-${tab}">
    ${renderRunTab(tab)}
  </section>`;
}

function renderApproval(approval) {
  return `<section class="approval" id="approval">
    <div class="approval-head">
      <div>
        <h2>${esc(approval.title)}</h2>
        <p>${esc(approval.body)}</p>
      </div>
      ${badge(`${approval.items.length} 项待处理`, "warning")}
    </div>
    ${approval.items
      .map(
        (item) => `<div class="approval-item">
          <strong>${esc(item.title)}</strong>
          <span class="mono">${esc(item.detail)}</span>
          <span style="color: var(--ink-3)">${esc(item.reason)}</span>
          <span class="spacer"></span>
          ${button("批准一次", "approve", "primary")}
          ${button("拒绝", "reject", "secondary")}
        </div>`,
      )
      .join("")}
  </section>`;
}

function renderCandidate() {
  const data = BUILD_STATES[state.build];
  const candidate = data.candidate;
  return `<section class="candidate-card">
    <div class="candidate-head">
      <div>
        <h2>候选决策</h2>
        <p>${esc(candidate.summary)}</p>
      </div>
    </div>
    ${candidate.blocked ? `<div class="notice warning" style="margin-top: 12px">${esc(candidate.blocked)}</div>` : ""}
  </section>`;
}

function renderFeedback() {
  const data = BUILD_STATES[state.build];
  if (!data.feedback.length) return "";
  return `<section class="card">
    <div class="card-head">
      <div><h2>关联反馈</h2><p>本次构建关联 ${data.feedback.length} 条反馈；激活后创建一次复跑，结果逐条采用。</p></div>
      ${badge(`${data.feedback.length} 条待复跑`, "warning")}
    </div>
    <div class="card-body">
      <ul class="feedback-list">
        ${data.feedback
          .map(
            (item) => `<li class="feedback-item">
              <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center">
                ${badge(item.status, "warning")}
                <span class="mono">${esc(item.id)}</span>
                <span class="meta" style="margin:0">${esc(item.task)}</span>
              </div>
              <p>${esc(item.text)}</p>
            </li>`,
          )
          .join("")}
      </ul>
      <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:12px">
        ${button("查看反馈来源", "feedback", "secondary")}
      </div>
      <p class="meta" style="margin-top: 8px">候选未激活，暂不能创建复跑；先继续修复或重新构建。</p>
    </div>
  </section>`;
}

function buildValidationMeta() {
  const value = BUILD_STATES[state.build].candidate.validation;
  if (value === "通过") {
    return {
      passed: true,
      tone: "success",
      label: "通过",
      summary: "6/6 样本通过；候选可以激活。",
      smoke: "6 / 6",
      regression: "通过",
    };
  }
  if (value === "等待中") {
    return {
      passed: false,
      tone: "info",
      label: "等待中",
      summary: "审批处理后会继续验证；当前没有验证结论。",
      smoke: "—",
      regression: "—",
    };
  }
  if (value === "未完成") {
    return {
      passed: false,
      tone: "neutral",
      label: "未完成",
      summary: "构建中断，验证没有完成；可以继续原会话。",
      smoke: "—",
      regression: "—",
    };
  }
  return {
    passed: false,
    tone: "warning",
    label: "未通过",
    summary: "4/6 样本通过；2 个 listing 页样本缺价格，候选不能激活。",
    smoke: "4 / 6",
    regression: "2 个失败",
  };
}

function buildRepairMeta() {
  if (state.build === "succeeded") {
    return { count: "0 / 1", text: "本次没有触发自动修复；首轮验证通过。" };
  }
  if (state.build === "candidate-failed") {
    return {
      count: "1 / 1",
      text: "第 1 轮已执行：补价格回退；仍有 2 个 listing 页样本缺价格。",
    };
  }
  if (state.build === "interrupted") {
    return { count: "—", text: "构建中断，修复轮次未完成。" };
  }
  if (state.build === "approval") {
    return { count: "0 / 1", text: "等待审批；批准后继续，尚未触发修复。" };
  }
  return { count: "0 / 1", text: "构建进行中；尚未触发自动修复。" };
}

function buildValidationActivityLine() {
  if (state.build === "succeeded") return "6/6 样本通过。";
  if (state.build === "candidate-failed") {
    return "4/6 样本通过，2 个 listing 页样本缺价格。";
  }
  if (state.build === "interrupted") return "构建中断，验证未完成。";
  if (state.build === "approval") return "等待审批；批准后继续验证。";
  return "正在验证 listing 页样本。";
}

function renderBuildOptions() {
  const options = {
    "candidate-failed": [
      [
        "继续修复",
        "以本次失败候选为起点新建修复构建；回归基线仍是站点生效规则。",
        true,
      ],
      [
        "重新构建",
        "按本次预算、存档和出口新建 build；旧构建、候选和证据保留。",
        false,
      ],
      [
        "全量重写",
        "从站点入口重新分析，可能改变发现源和范围；市场和币种不变。",
        false,
      ],
    ],
    succeeded: [
      [
        "激活候选",
        "激活后成为站点生效规则；后续新建运行使用新版本，旧运行不变。",
        true,
      ],
      [
        "放弃候选",
        "保留旧规则；候选和验证证据仍可在构建记录中查看。",
        false,
      ],
    ],
    interrupted: [
      [
        "继续原会话",
        "沿用同一 build、会话和工作区；不创建新的 build。",
        true,
      ],
      [
        "重新构建",
        "按原参数新建 build；旧构建、会话和证据保留。",
        false,
      ],
    ],
  }[state.build];
  if (!options?.length) return "";
  return `<section class="card">
    <div class="card-head">
      <div><h2>下一步选择</h2><p>页头主操作执行推荐路径；其他路径在“更多”里。</p></div>
      ${badge("决策树", "neutral")}
    </div>
    <div class="card-body">
      <div class="option-list">
        ${options
          .map(
            ([title, text, recommended]) => `<div class="option ${recommended ? "is-recommended" : ""}">
              <div class="option-head">
                <span>${esc(title)}</span>
                ${recommended ? badge("推荐", "success") : badge("备选", "neutral")}
              </div>
              <p>${esc(text)}</p>
            </div>`,
          )
          .join("")}
      </div>
      <p class="option-hint">不在首屏并列五个恢复动作；推荐路径之外的动作只保留入口和后果说明。</p>
    </div>
  </section>`;
}

function renderBuildDecision() {
  const running = state.build === "running" || state.build === "approval";
  return `${running ? `<section class="card">
    <div class="card-head"><div><h2>当前步骤</h2><p>构建中只展示最近活动；完整时间线在过程页签。</p></div>${badge(state.build === "approval" ? "等待审批" : "运行中", state.build === "approval" ? "warning" : "info")}</div>
    <div class="card-body">
      <ol class="timeline">
        <li><time>14:04</time><span class="node">↻</span><span><strong>主机验证</strong> · ${esc(buildValidationActivityLine())}</span></li>
        <li><time>14:03</time><span class="node">＋</span><span><strong>生成规则</strong> · 写入候选规则 2026.11.30-1。</span></li>
        <li><time>14:02</time><span class="node">…</span><span><strong>读取站点</strong> · 首页和 2 个 listing 页。</span></li>
      </ol>
    </div>
  </section>` : ""}
  ${renderCandidate()}
  ${running ? "" : renderBuildOptions()}
  ${renderFeedback()}
  ${note("候选决策区只保留结论、阻断原因和下一步；完整差异、回归样本和 trace 在证据／过程页签。")}`;
}

function renderBuildEvidence() {
  const data = BUILD_STATES[state.build];
  const evaluation = buildValidationMeta();
  return `<section class="card">
    <div class="card-head">
      <div><h2>验证证据</h2><p>字段变更、候选冒烟、同页回归和内容审计。</p></div>
      ${badge(evaluation.label, evaluation.tone)}
    </div>
    <div class="card-body">
      <div class="notice ${evaluation.tone}">${esc(evaluation.summary)}</div>
      <div class="table-wrap" style="margin-top: 12px">
        <table>
          <thead><tr><th>检查</th><th>结果</th><th>说明</th></tr></thead>
          <tbody>
            <tr><td>候选冒烟</td><td>${evaluation.smoke}</td><td>首页、listing 页和商品页</td></tr>
            <tr><td>同页回归</td><td>${evaluation.regression}</td><td>价格、描述、主图</td></tr>
            <tr><td>内容审计</td><td>${evaluation.passed ? "20 / 20" : "—"}</td><td>描述长度与主图</td></tr>
            <tr><td>币种</td><td>EUR</td><td>与任务市场一致</td></tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>

  <section class="card">
    <div class="card-head"><div><h2>字段变更</h2><p>只列本次规则变更的字段和样本。</p></div>${badge("3 项", "neutral")}</div>
    <div class="card-body">
      <div class="table-wrap">
        <table>
          <thead><tr><th>字段</th><th>变更前</th><th>变更后</th></tr></thead>
          <tbody>
            <tr><td>price</td><td>列表页单个选择器</td><td>列表页 + 商品页回退</td></tr>
            <tr><td>description</td><td>只取第一段</td><td>合并正文段落</td></tr>
            <tr><td>primary_image</td><td>只取 src</td><td>srcset + base href 补全</td></tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>

  <section class="card">
    <div class="card-head"><div><h2>回归样本</h2><p>失败样本保留 URL 和原因，便于复核。</p></div></div>
    <div class="card-body">
      <ul class="feedback-list">
        <li class="feedback-item"><strong>listing 页 A</strong> · /produkt/kelim-teppich · ${badge(evaluation.passed ? "通过" : evaluation.label === "未通过" ? "缺价格" : evaluation.label, evaluation.passed ? "success" : evaluation.tone)}</li>
        <li class="feedback-item"><strong>listing 页 B</strong> · /produkt/wollteppich · ${badge(evaluation.passed ? "通过" : evaluation.label === "未通过" ? "缺价格" : evaluation.label, evaluation.passed ? "success" : evaluation.tone)}</li>
      </ul>
    </div>
  </section>
  ${note("证据层只放“能不能激活”的证据；修复轮次、trace 和 session 归过程层。")}`;
}

function renderBuildProcess() {
  const data = BUILD_STATES[state.build];
  const repair = buildRepairMeta();
  const verifying = state.build === "running" || state.build === "approval";
  return `<section class="card">
    <div class="card-head"><div><h2>Agent 活动</h2><p>思考、工具调用和结论；完整 trace 可下载。</p></div>${badge("有界滚动", "neutral")}</div>
    <div class="card-body">
      <ol class="timeline">
        <li><time>14:04</time><span class="node">${verifying ? "↻" : "✓"}</span><span><strong>${verifying ? "主机验证进行中" : "主机验证结果"}</strong> · ${esc(buildValidationActivityLine())}</span></li>
        <li><time>14:03</time><span class="node">↻</span><span><strong>修复价格选择器</strong> · 增加商品页回退；同页回归重跑。</span></li>
        <li><time>14:03</time><span class="node">＋</span><span><strong>写入候选规则</strong> · 规则版本 2026.11.30-1。</span></li>
        <li><time>14:02</time><span class="node">…</span><span><strong>分析 listing 页</strong> · 发现分页和懒加载；记录 2 个入口。</span></li>
        <li><time>14:02</time><span class="node">…</span><span><strong>读取首页</strong> · 识别站点语言 de-DE 和币种 EUR。</span></li>
        <li><time>14:01</time><span class="node">▶</span><span><strong>构建开始</strong> · 模型 claude-sonnet-4.5，预算 600 秒。</span></li>
      </ol>
    </div>
  </section>

  <section class="card">
    <div class="card-head"><div><h2>修复轮次</h2><p>自动修复由主机验证失败触发；每轮使用同一会话。</p></div>${badge(repair.count, "neutral")}</div>
    <div class="card-body">
      <div class="notice ${buildValidationMeta().tone}">${esc(repair.text)}</div>
    </div>
  </section>

  <section class="card">
    <div class="card-head"><div><h2>Trace 与技术事实</h2><p>排障和审计用；默认不在首屏展开。</p></div></div>
    <div class="card-body">
      <div style="display:flex;flex-wrap:wrap;gap:8px">
        ${button("下载构建过程", "download-trace", "secondary")}
        ${button("下载 trace.json", "download-trace", "secondary")}
      </div>
      <details class="diagnosis-card" style="margin-top:12px">
        <summary>技术事实 <span>模型、会话、工作区、tokens</span></summary>
        <div class="diagnosis-body">
          <dl class="facts" style="padding:0">
            ${fact("模型", "claude-sonnet-4.5")}
            ${fact("耗时", "114 秒")}
            ${fact("会话", `<span class="mono">ses_7f3a…</span>`)}
            ${fact("工作区", `<span class="mono">out/builds/${BUILD_ID}/</span>`)}
            ${fact("队列", "第 1 位 · 已结束")}
            ${fact("Tokens", "输入 38,420 / 输出 12,860（含推理）")}
            ${fact("思考采集", "实时 + trace")}
            ${fact("样例存档", "12 页 / 3.4 MB")}
          </dl>
        </div>
      </details>
    </div>
  </section>
  ${note("过程层保留完整时间线、修复轮次和 trace；技术事实在二级折叠，不占构建首屏。")}`;
}

function renderBuildTab(tab) {
  if (tab === "evidence") return renderBuildEvidence();
  if (tab === "process") return renderBuildProcess();
  return renderBuildDecision();
}

function renderBuild() {
  const data = BUILD_STATES[state.build];
  const tab = state.buildTab || data.tab || "decision";
  return `<div class="page-head">
    <a class="back" href="#" data-action="back">← 返回构建记录</a>
    <div class="head-row">
      <div class="head-main">
        <p class="eyebrow">构建详情</p>
        <div class="title-row">
          <h1>${SITE}</h1>
          ${data.badges.map(([text, tone]) => badge(text, tone)).join("")}
        </div>
        <p class="subtitle">${esc(data.headline)}</p>
        <p class="meta">
          <span>构建 <span class="mono">${BUILD_ID}</span></span>
          <span>模型 claude-sonnet-4.5</span>
          <span>更新 2026-11-30 14:05</span>
        </p>
      </div>
      <div class="head-actions">
        ${button(...data.primary)}
        ${data.secondaries.map((item) => button(...item)).join("")}
        ${button("更多", "more", "secondary")}
        <button class="icon-button" type="button" data-action="refresh" aria-label="刷新构建详情">↻</button>
      </div>
    </div>
    ${note("审批是唯一必须打断用户的事，固定在结论之前；五个恢复动作按分支显示，不再并列。")}
  </div>

  ${data.approval ? renderApproval(data.approval) : ""}

  <section class="decision-card ${data.tone}">
    <div>
      <p class="decision-label">构建结论</p>
      <h2>${esc(data.headline)}</h2>
      <p>${esc(data.body)}</p>
    </div>
    <div class="decision-metrics">
      ${data.metrics.map(([label, value, hint]) => metric(label, value, hint)).join("")}
    </div>
  </section>

  ${renderTabs("build", [
    ["decision", "决策", data.candidate.validation === "通过" ? "可激活" : ""],
    ["evidence", "证据", "1"],
    ["process", "过程", ""],
  ], tab, "构建视图")}
  <section class="tab-panel" role="tabpanel" id="build-panel-${tab}" aria-labelledby="build-tab-${tab}">
    ${renderBuildTab(tab)}
  </section>`;
}

function render() {
  const page = $("#page");
  const html =
    state.page === "task" ? renderTask() : state.page === "run" ? renderRun() : renderBuild();
  page.innerHTML = html;
  document.body.classList.toggle("show-notes", state.notes);
  $("#app").classList.toggle("is-narrow", state.narrow);
  updateControls();
  updateHash();
}

function updateControls() {
  const pageSelect = $("#page-select");
  const stateSelect = $("#state-select");
  if (pageSelect) pageSelect.value = state.page;
  if (stateSelect) {
    const options = PAGE_STATES[state.page];
    stateSelect.innerHTML = options
      .map(([value, label]) => `<option value="${value}">${esc(label)}</option>`)
      .join("");
    stateSelect.value = state[state.page];
  }

  const narrowButton = $("#narrow-toggle");
  if (narrowButton) {
    narrowButton.textContent = state.narrow ? "退出窄屏" : "窄屏预览";
    narrowButton.classList.toggle("is-on", state.narrow);
  }

  const notesButton = $("#notes-toggle");
  if (notesButton) {
    notesButton.textContent = state.notes ? "隐藏设计说明" : "显示设计说明";
    notesButton.classList.toggle("is-on", state.notes);
  }

  const breadcrumbs = {
    task: ["任务工作台", "任务详情"],
    run: ["运行记录", "运行详情"],
    build: ["构建记录", "构建详情"],
  };
  const [parent, current] = breadcrumbs[state.page];
  const breadcrumb = $("#breadcrumb");
  if (breadcrumb) {
    breadcrumb.innerHTML = `<span>${parent}</span><span aria-hidden="true">/</span><strong>${current}</strong>`;
  }

  $$("[data-nav]").forEach((item) => {
    item.classList.toggle("is-active", item.dataset.nav === state.page);
  });

  const title = {
    task: "任务详情",
    run: "运行详情",
    build: "构建详情",
  }[state.page];
  document.title = `${title} · 详情页 IA 原型`;
}

function updateHash() {
  const params = new URLSearchParams();
  params.set("page", state.page);
  params.set("state", state[state.page]);
  if (state.page === "run") params.set("tab", state.runTab);
  if (state.page === "build") params.set("tab", state.buildTab);
  if (state.narrow) params.set("narrow", "1");
  if (state.notes) params.set("notes", "1");
  history.replaceState(null, "", `#${params.toString()}`);
}

function readHash() {
  const params = new URLSearchParams(location.hash.replace(/^#/, ""));
  const page = params.get("page");
  if (page && hasPage(page)) state.page = page;
  const pageState = params.get("state");
  if (pageState && PAGE_STATES[state.page].some(([value]) => value === pageState)) {
    state[state.page] = pageState;
  }
  const tab = params.get("tab");
  if (state.page === "run" && ["result", "accept", "diagnose"].includes(tab)) {
    state.runTab = tab;
  }
  if (state.page === "build" && ["decision", "evidence", "process"].includes(tab)) {
    state.buildTab = tab;
  }
  state.narrow = params.get("narrow") === "1";
  state.notes = params.get("notes") === "1";
}

function setPage(page, runState, buildState) {
  if (!hasPage(page)) return;
  state.page = page;
  if (runState && PAGE_STATES.run.some(([value]) => value === runState)) {
    state.run = runState;
  }
  if (buildState && PAGE_STATES.build.some(([value]) => value === buildState)) {
    state.build = buildState;
  }
  if (page === "run") state.runTab = RUN_STATES[state.run].tab;
  if (page === "build") state.buildTab = BUILD_STATES[state.build].tab;
  state.showFailed = false;
  render();
  $("#page").focus({ preventScroll: true });
  window.scrollTo({ top: 0, behavior: "auto" });
}

function setState(value) {
  if (!PAGE_STATES[state.page].some(([item]) => item === value)) return;
  state[state.page] = value;
  if (state.page === "run") state.runTab = RUN_STATES[value].tab;
  if (state.page === "build") state.buildTab = BUILD_STATES[value].tab;
  state.showFailed = false;
  render();
  $("#page").focus({ preventScroll: true });
}

let toastTimer = 0;

function toast(message) {
  const element = $("#toast");
  if (!element) return;
  element.textContent = message;
  element.classList.add("is-on");
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => {
    element.classList.remove("is-on");
  }, 2600);
}

function scrollToApproval() {
  const target = $("#approval");
  if (target) {
    target.scrollIntoView({ block: "start", behavior: "smooth" });
    target.querySelector("button")?.focus({ preventScroll: true });
  } else {
    toast("当前状态没有待审批请求。");
  }
}

function handleAction(action) {
  const messages = {
    back: "返回列表（原型未实现）。",
    workbench: "返回任务工作台（原型未实现）。",
    settings: "打开规则与设置（原型未实现）。",
    menu: "打开导航（原型未实现）。",
    refresh: "已刷新（模拟）。",
    "export-task": "开始导出任务当前交付（模拟）。",
    "export-run": "开始导出本次运行（模拟）。",
    "new-run": "新建运行需要确认；原型不提交。",
    "pause-run": "暂停请求已受理（模拟）。",
    "continue-run": "续采会沿用当前运行和已采数据（模拟）。",
    "failed-items": "已定位到失败项（模拟）。",
    feedback: "打开结果验收并聚焦反馈（模拟）。",
    more: "更多操作：取消、归档、清理、复制编号（模拟）。",
    "rule-drawer": "打开规则与修复抽屉（模拟）。",
    "rule-diff": "展示任务绑定与站点生效版本的差异（模拟）。",
    "start-build": "创建接入构建（模拟）。",
    "open-builds": "打开构建记录（模拟）。",
    "task-config": "展开任务配置。",
    "run-accept": "切换到验收页签。",
    fullscreen: "全屏查看结果（模拟）。",
    "preview-settings": "打开预览设置（模拟）。",
    "pause-build": "暂停构建请求已受理（模拟）。",
    "continue-build": "继续原会话（模拟）。",
    "rebuild-build": "重新构建会创建新 build（模拟）。",
    "repair-candidate": "基于候选继续修复（模拟）。",
    "activate-candidate": "激活候选（模拟），需要确认。",
    "create-rerun": "创建复跑运行（模拟）。",
    approve: "已批准一次（模拟）。",
    reject: "已拒绝（模拟）。",
    "download-trace": "下载 trace（模拟）。",
    "build-evidence": "切换到证据页签。",
    "build-process": "切换到过程页签。",
    "build-facts": "展开技术事实。",
    "focus-approval": "滚动到待审批请求。",
    "open-task": "打开任务详情（模拟）。",
  };

  if (action === "failed-items") {
    const runData = RUN_STATES[state.run];
    if (runData.tableRows.length) state.showFailed = !state.showFailed;
    state.runTab = "result";
    render();
    const target = $$("#page .card-head h2").find((item) => item.textContent === "失败项");
    target?.closest(".card")?.scrollIntoView({ block: "start", behavior: "smooth" });
    return;
  }

  if (action === "focus-approval") {
    scrollToApproval();
    return;
  }

  if (action === "run-accept") {
    state.runTab = "accept";
    render();
    $("#run-tab-accept")?.focus();
    return;
  }

  if (action === "build-evidence" || action === "build-process") {
    state.buildTab = action === "build-evidence" ? "evidence" : "process";
    render();
    $(`#build-tab-${state.buildTab}`)?.focus();
    return;
  }

  if (action === "task-config") {
    const details = $$("#page details");
    const target = details.find((item) => item.textContent.includes("任务配置与来源"));
    if (target) {
      target.open = true;
      target.scrollIntoView({ block: "start", behavior: "smooth" });
    }
    return;
  }

  if (action === "open-run") {
    setPage("run", state.task === "running" ? "running" : "completed");
    return;
  }

  if (action === "open-task") {
    setPage("task");
    return;
  }

  toast(messages[action] || "原型未实现这个动作。");
}

document.addEventListener("click", (event) => {
  const tab = event.target.closest("[data-tab]");
  if (tab) {
    event.preventDefault();
    const value = tab.dataset.tab;
    if (state.page === "run") {
      state.runTab = value;
    } else if (state.page === "build") {
      state.buildTab = value;
    }
    render();
    $(`#${state.page}-tab-${value}`)?.focus();
    return;
  }

  const pageLink = event.target.closest("[data-page]");
  if (pageLink) {
    event.preventDefault();
    setPage(
      pageLink.dataset.page,
      pageLink.dataset.runState,
      pageLink.dataset.buildState,
    );
    return;
  }

  const actionElement = event.target.closest("[data-action]");
  if (!actionElement) return;
  event.preventDefault();
  handleAction(actionElement.dataset.action);
});

document.addEventListener("keydown", (event) => {
  const tab = event.target.closest("[data-tab]");
  if (!tab) return;
  const tabs = $$("[data-tab]", tab.closest('[role="tablist"]'));
  if (!tabs.length) return;
  const index = tabs.indexOf(tab);
  let next = null;
  if (event.key === "ArrowRight") next = tabs[(index + 1) % tabs.length];
  if (event.key === "ArrowLeft") next = tabs[(index - 1 + tabs.length) % tabs.length];
  if (event.key === "Home") next = tabs[0];
  if (event.key === "End") next = tabs[tabs.length - 1];
  if (!next) return;
  event.preventDefault();
  next.click();
});

$("#page-select")?.addEventListener("change", (event) => {
  setPage(event.target.value);
});

$("#state-select")?.addEventListener("change", (event) => {
  setState(event.target.value);
});

$("#narrow-toggle")?.addEventListener("click", () => {
  state.narrow = !state.narrow;
  render();
});

$("#notes-toggle")?.addEventListener("click", () => {
  state.notes = !state.notes;
  render();
});

$("#hide-review")?.addEventListener("click", () => {
  $("#reviewbar").hidden = true;
  $("#show-review").hidden = false;
});

$("#show-review")?.addEventListener("click", () => {
  $("#reviewbar").hidden = false;
  $("#show-review").hidden = true;
});

readHash();
render();
