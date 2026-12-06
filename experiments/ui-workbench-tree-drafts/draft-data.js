/*
 * 工作台任务树改版草稿 · 合成示例数据
 * 只服务于静态原型，不读取接口、不写入账本。
 * 字段命名尽量贴近 app/frontend/src/lib/api.ts 的 WorkbenchNode。
 */
(function () {
  const nodes = [
    {
      id: "n-skatepro",
      type: "task",
      parent: null,
      sort: 10,
      name: "SkatePro España",
      domain: "skatepro.es",
      path: "根目录",
      mode: "formal",
      rule: "2026.12.05-5",
      runCount: 4,
      state: "RUNNING",
      progress: { processed: 2847, total: 6620, valid: 2801, failed: 6, percent: 43 },
      startedAt: "今天 15:42",
      updatedAt: "17:38",
      note: "正在采集；暂停或取消在运行菜单中操作。",
    },
    {
      id: "g-fr",
      type: "group",
      parent: null,
      sort: 20,
      name: "法国 / 纺织",
    },
    {
      id: "g-tissus",
      type: "group",
      parent: "g-fr",
      sort: 10,
      name: "tissus",
    },
    {
      id: "g-2026-12",
      type: "group",
      parent: "g-tissus",
      sort: 10,
      name: "2026-12",
    },
    {
      id: "n-tissus-net",
      type: "task",
      parent: "g-2026-12",
      sort: 10,
      name: "tissus.net",
      domain: "tissus.net",
      path: "法国 / 纺织 / tissus / 2026-12",
      mode: "formal",
      rule: null,
      runCount: 0,
      state: "ONBOARDING",
      build: { state: "FINISHED", outcome: "failed" },
      updatedAt: "12-04 19:12",
      note: "还没有可用规则；构建失败，打开构建记录查看原因并重试。",
    },
    {
      id: "n-bennytex",
      type: "task",
      parent: "g-fr",
      sort: 20,
      name: "bennytex.com 全量",
      domain: "bennytex.com",
      path: "法国 / 纺织",
      mode: "formal",
      rule: "2026.11.26-2",
      runCount: 9,
      state: "PARTIAL",
      progress: { processed: 3200, total: 3200, valid: 1201, failed: 4, percent: 100 },
      needsUpdate: true,
      resultStale: true,
      updatedAt: "11-27 08:42",
      note: "部分完成；最近结果基于旧规则，仅供对照。",
    },
    {
      id: "n-saint-james",
      type: "task",
      parent: "g-fr",
      sort: 30,
      name: "saint-james.com",
      domain: "saint-james.com",
      path: "法国 / 纺织",
      mode: "formal",
      rule: "2026.11.24-1",
      runCount: 2,
      state: "PAUSED",
      progress: { processed: 320, total: 880, valid: 310, failed: 2, percent: 36 },
      startedAt: "今天 14:02",
      updatedAt: "14:10",
      note: "运行已暂停；继续或取消在运行菜单中操作。",
    },
    {
      id: "g-archive",
      type: "group",
      parent: "g-fr",
      sort: 40,
      name: "归档",
      collapsed: true,
    },
    {
      id: "n-old-1",
      type: "task",
      parent: "g-archive",
      sort: 10,
      name: "maison-standard.fr",
      domain: "maison-standard.fr",
      path: "法国 / 纺织 / 归档",
      mode: "formal",
      rule: "2026.10.18-1",
      runCount: 6,
      state: "COMPLETED",
      progress: { processed: 860, total: 860, valid: 842, failed: 3, percent: 100 },
      updatedAt: "10-28 11:20",
      note: "最近一次运行已完成。",
    },
    {
      id: "n-old-2",
      type: "task",
      parent: "g-archive",
      sort: 20,
      name: "lin-coton.fr",
      domain: "lin-coton.fr",
      path: "法国 / 纺织 / 归档",
      mode: "formal",
      rule: "2026.10.11-2",
      runCount: 1,
      state: "CANCELLED",
      progress: { processed: 120, total: 120, valid: 60, failed: 0, percent: 100 },
      updatedAt: "10-19 09:03",
      note: "最近一次运行已取消。",
    },
    {
      id: "g-de",
      type: "group",
      parent: null,
      sort: 30,
      name: "德国 / 户外",
    },
    {
      id: "n-bergfreunde",
      type: "task",
      parent: "g-de",
      sort: 10,
      name: "bergfreunde.de",
      domain: "bergfreunde.de",
      path: "德国 / 户外",
      mode: "formal",
      rule: "2026.12.04-3",
      runCount: 12,
      state: "RUNNING",
      progress: { processed: 1240, total: 1824, valid: 1218, failed: 18, percent: 68 },
      startedAt: "今天 16:50",
      updatedAt: "17:39",
      note: "正在采集；暂停或取消在运行菜单中操作。",
    },
    {
      id: "n-globetrotter",
      type: "task",
      parent: "g-de",
      sort: 20,
      name: "globetrotter.de",
      domain: "globetrotter.de",
      path: "德国 / 户外",
      mode: "formal",
      rule: "2026.12.04-3",
      runCount: 3,
      state: "QUEUED",
      progress: { processed: 0, total: 1500, valid: 0, failed: 0, percent: 0 },
      updatedAt: "17:20",
      note: "正在等待执行器接管。",
    },
    {
      id: "n-decathlon",
      type: "task",
      parent: "g-de",
      sort: 30,
      name: "decathlon.de",
      domain: "decathlon.de",
      path: "德国 / 户外",
      mode: "formal",
      rule: "2026.11.30-2",
      runCount: 7,
      state: "CONTINUE",
      progress: { processed: 980, total: 3200, valid: 960, failed: 12, percent: 31 },
      stopReason: "预算耗尽",
      updatedAt: "今天 12:11",
      note: "预算耗尽；保留已采数据继续采集。",
    },
    {
      id: "n-camping",
      type: "task",
      parent: "g-de",
      sort: 40,
      name: "camping-wagner.de",
      domain: "camping-wagner.de",
      path: "德国 / 户外",
      mode: "formal",
      rule: "2026.11.30-1",
      runCount: 5,
      state: "COMPLETED",
      progress: { processed: 3420, total: 3420, valid: 3380, failed: 9, percent: 100 },
      needsUpdate: true,
      updatedAt: "11-30 18:42",
      note: "最近一次运行已完成；站点有新的候选规则。",
    },
    {
      id: "n-alpkit",
      type: "task",
      parent: "g-de",
      sort: 50,
      name: "alpkit.com",
      domain: "alpkit.com",
      path: "德国 / 户外",
      mode: "sample",
      rule: "2026.11.28-1",
      runCount: 1,
      state: "SAMPLE_ONLY",
      progress: null,
      updatedAt: "12-02 10:30",
      note: "只有试采记录，还没有正式运行。",
    },
    {
      id: "g-longtail",
      type: "group",
      parent: "g-de",
      sort: 60,
      name: "长尾站点",
    },
    {
      id: "n-outdoor-shop",
      type: "task",
      parent: "g-longtail",
      sort: 10,
      name: "outdoor-shop.de",
      domain: "outdoor-shop.de",
      path: "德国 / 户外 / 长尾站点",
      mode: "formal",
      rule: "2026.12.01-1",
      runCount: 0,
      state: "NOT_STARTED",
      note: "规则已就绪，可以开始第一次采集。",
    },
    {
      id: "g-uk",
      type: "group",
      parent: null,
      sort: 40,
      name: "英国 / 家居",
    },
    {
      id: "n-made",
      type: "task",
      parent: "g-uk",
      sort: 10,
      name: "made.com",
      domain: "made.com",
      path: "英国 / 家居",
      mode: "formal",
      rule: null,
      runCount: 0,
      state: "BUILDING",
      build: { state: "RUNNING", outcome: null },
      updatedAt: "今天 17:31",
      note: "正在生成接入规则，完成后可激活。",
    },
    {
      id: "n-furniture123",
      type: "task",
      parent: "g-uk",
      sort: 20,
      name: "furniture123.co.uk",
      domain: "furniture123.co.uk",
      path: "英国 / 家居",
      mode: "formal",
      rule: null,
      runCount: 0,
      state: "BUILD_READY",
      build: { state: "FINISHED", outcome: "succeeded" },
      updatedAt: "今天 16:08",
      note: "构建已完成，激活规则后即可开始采集。",
    },
    {
      id: "n-dunelm",
      type: "task",
      parent: "g-uk",
      sort: 30,
      name: "dunelm.com",
      domain: "dunelm.com",
      path: "英国 / 家居",
      mode: "formal",
      rule: null,
      runCount: 0,
      state: "BUILD_FAILED",
      build: { state: "FINISHED", outcome: "failed" },
      updatedAt: "今天 15:26",
      note: "构建失败；打开构建记录查看原因并重试。",
    },
    {
      id: "n-habitat",
      type: "task",
      parent: "g-uk",
      sort: 40,
      name: "habitat.co.uk",
      domain: "habitat.co.uk",
      path: "英国 / 家居",
      mode: "formal",
      rule: "2026.11.29-2",
      runCount: 0,
      state: "NOT_STARTED",
      note: "规则已就绪，可以开始第一次采集。",
    },
    {
      id: "n-argos",
      type: "task",
      parent: "g-uk",
      sort: 50,
      name: "argos.co.uk",
      domain: "argos.co.uk",
      path: "英国 / 家居",
      mode: "formal",
      rule: "2026.11.21-2",
      runCount: 2,
      state: "FAILED",
      progress: { processed: 0, total: 2400, valid: 0, failed: 12, percent: 0 },
      stopReason: "访问被拒绝（403）",
      updatedAt: "今天 09:18",
      note: "访问被拒绝（403）；检查代理或站点权限后重试。",
    },
    {
      id: "g-empty",
      type: "group",
      parent: null,
      sort: 50,
      name: "待整理",
    },
  ];

  const byId = new Map(nodes.map((node) => [node.id, node]));

  const STATUS = {
    RUNNING: { label: "运行中", tone: "info", icon: "activity", short: "运行中" },
    QUEUED: { label: "排队中", tone: "warning", icon: "clock", short: "排队" },
    PAUSED: { label: "已暂停", tone: "warning", icon: "pause", short: "暂停" },
    COMPLETED: { label: "完成", tone: "success", icon: "check", short: "完成" },
    PARTIAL: { label: "部分完成", tone: "warning", icon: "alert", short: "部分" },
    FAILED: { label: "失败", tone: "danger", icon: "x", short: "失败" },
    CANCELLED: { label: "已取消", tone: "neutral", icon: "slash", short: "取消" },
    CONTINUE: { label: "可续采", tone: "warning", icon: "rotate", short: "续采" },
    NOT_STARTED: { label: "未开始", tone: "neutral", icon: "circle", short: "未开始" },
    ONBOARDING: { label: "待接入", tone: "warning", icon: "plug", short: "待接入" },
    BUILDING: { label: "构建中", tone: "info", icon: "loader", short: "构建中" },
    BUILD_READY: { label: "待激活", tone: "warning", icon: "branch", short: "待激活" },
    BUILD_FAILED: { label: "构建失败", tone: "danger", icon: "alert", short: "失败" },
    SAMPLE_ONLY: { label: "仅试采", tone: "neutral", icon: "flask", short: "仅试采" },
  };

  const MODE_LABEL = { formal: "正式", sample: "试采" };

  function childrenOf(parentId) {
    return nodes
      .filter((node) => node.parent === parentId)
      .sort((a, b) => (a.sort ?? 0) - (b.sort ?? 0));
  }

  function descendants(nodeId) {
    const result = [];
    const pending = [...childrenOf(nodeId)];
    while (pending.length) {
      const node = pending.shift();
      result.push(node);
      pending.push(...childrenOf(node.id));
    }
    return result;
  }

  function taskIdsUnder(groupId) {
    return descendants(groupId)
      .filter((node) => node.type === "task")
      .map((node) => node.id);
  }

  function groupStats(groupId) {
    const tasks = descendants(groupId).filter((node) => node.type === "task");
    const running = tasks.filter((task) => task.state === "RUNNING").length;
    const active = tasks.filter((task) =>
      ["RUNNING", "QUEUED", "PAUSED", "BUILDING"].includes(task.state),
    ).length;
    const attention = tasks.filter(needsAttention).length;
    return { taskCount: tasks.length, running, active, attention };
  }

  function needsAttention(task) {
    return Boolean(
      task.needsUpdate ||
        task.resultStale ||
        ["PAUSED", "PARTIAL", "FAILED", "CONTINUE", "ONBOARDING", "BUILD_READY", "BUILD_FAILED"].includes(
          task.state,
        ),
    );
  }

  function statusOf(task) {
    return STATUS[task.state] || STATUS.NOT_STARTED;
  }

  function showDomain(task) {
    if (!task.domain) return false;
    return !task.name.toLowerCase().includes(task.domain.toLowerCase());
  }

  function formatNum(value) {
    return new Intl.NumberFormat("zh-CN").format(Number(value || 0));
  }

  function progressOf(task) {
    const progress = task.progress || {};
    const total = Number(progress.total || 0);
    const processed = Number(progress.processed || 0);
    const percent =
      typeof progress.percent === "number"
        ? progress.percent
        : total > 0
          ? Math.min(100, Math.round((processed / total) * 100))
          : 0;
    return {
      processed,
      total,
      valid: Number(progress.valid || 0),
      failed: Number(progress.failed || 0),
      percent,
    };
  }

  /**
   * 紧凑视图右列的「数据量」，对应参考稿里靠右对齐的数字列：
   * 运行中显示已处理数，结束运行显示有效数，失败显示失败数，其余留空。
   */
  function dataVolumeOf(task) {
    const progress = progressOf(task);
    if (["RUNNING", "PAUSED", "CONTINUE"].includes(task.state)) {
      return progress.processed;
    }
    if (["COMPLETED", "PARTIAL"].includes(task.state)) {
      return progress.valid;
    }
    if (task.state === "FAILED") {
      return progress.failed;
    }
    if (task.state === "CANCELLED") {
      return progress.processed;
    }
    return null;
  }

  function dataVolumeText(task) {
    const value = dataVolumeOf(task);
    return value == null ? "—" : formatNum(value);
  }

  function progressText(task) {
    const progress = progressOf(task);
    switch (task.state) {
      case "RUNNING":
      case "PAUSED":
      case "CONTINUE":
        return `${progress.percent}%`;
      case "QUEUED":
        return "等待";
      case "COMPLETED":
      case "PARTIAL":
        return `${formatNum(progress.valid)} 件`;
      case "FAILED":
        return progress.failed ? `${formatNum(progress.failed)} 失败` : "失败";
      case "CANCELLED":
        return "已取消";
      case "ONBOARDING":
        return "无规则";
      case "BUILDING":
        return "生成中";
      case "BUILD_READY":
        return "构建成功";
      case "BUILD_FAILED":
        return "查看";
      case "SAMPLE_ONLY":
        return "1 次";
      default:
        return "待启动";
    }
  }

  function progressDetail(task) {
    const progress = progressOf(task);
    if (["RUNNING", "PAUSED", "CONTINUE", "QUEUED"].includes(task.state)) {
      return `${formatNum(progress.processed)} / ${formatNum(progress.total)}`;
    }
    if (task.state === "COMPLETED" || task.state === "PARTIAL") {
      return `有效 ${formatNum(progress.valid)} · 失败 ${formatNum(progress.failed)}`;
    }
    if (task.state === "FAILED") return task.stopReason || "运行失败";
    if (task.state === "SAMPLE_ONLY") return `最近试采 ${task.updatedAt}`;
    if (task.state === "ONBOARDING") return "还没有可用规则";
    if (task.state === "BUILD_READY") return "构建成功，待激活规则";
    if (task.state === "BUILDING") return "正在生成接入规则";
    if (task.state === "BUILD_FAILED") return "构建失败，可重试";
    if (task.state === "NOT_STARTED") return `规则 v${task.rule || "—"}`;
    if (task.state === "CANCELLED") return "最近一次运行已取消";
    return task.note || "";
  }

  function exceptionsOf(task) {
    const items = [];
    if (task.needsUpdate) {
      items.push({ label: "有候选", tone: "warning", icon: "branch" });
    }
    if (task.resultStale) {
      items.push({ label: "旧结果", tone: "danger", icon: "alert" });
    }
    if (task.state === "ONBOARDING" && task.build && task.build.outcome === "failed") {
      items.push({ label: "构建失败", tone: "danger", icon: "alert" });
    }
    if (task.state === "FAILED" && task.stopReason) {
      items.push({ label: task.stopReason, tone: "danger", icon: "x" });
    }
    if (task.state === "CONTINUE") {
      items.push({ label: "预算耗尽", tone: "warning", icon: "rotate" });
    }
    if (task.state === "PAUSED") {
      items.push({ label: "可继续", tone: "warning", icon: "pause" });
    }
    return items;
  }

  function quickActionOf(task) {
    switch (task.state) {
      case "NOT_STARTED":
        return { kind: "start", label: "开始采集", icon: "play" };
      case "CONTINUE":
        return { kind: "continue", label: "续采", icon: "rotate" };
      case "COMPLETED":
      case "PARTIAL":
      case "FAILED":
      case "CANCELLED":
        return { kind: "start", label: "再次采集", icon: "play" };
      case "SAMPLE_ONLY":
        return { kind: "start", label: "开始正式采集", icon: "play" };
      case "ONBOARDING":
        return { kind: "build", label: "打开接入构建", icon: "branch" };
      case "BUILD_READY":
        return { kind: "build", label: "激活规则", icon: "branch" };
      case "BUILDING":
        return { kind: "build", label: "查看构建", icon: "loader" };
      case "BUILD_FAILED":
        return { kind: "build", label: "查看构建", icon: "alert" };
      default:
        return null;
    }
  }

  function ruleHint(task) {
    if (!task.rule) return "无规则";
    return `v${task.rule}`;
  }

  window.DEMO = {
    nodes,
    byId,
    STATUS,
    MODE_LABEL,
    childrenOf,
    descendants,
    taskIdsUnder,
    groupStats,
    idsUnder: taskIdsUnder,
    needsAttention,
    statusOf,
    showDomain,
    formatNum,
    progressOf,
    progressText,
    progressDetail,
    dataVolumeOf,
    dataVolumeText,
    exceptionsOf,
    quickActionOf,
    ruleHint,
  };
})();
