/* Generic manual collector editor prototype (v2).
   Static draft: synthetic sample data only, no fetching/saving/activation. */

const METHOD_LABELS = {
  css: "CSS",
  css_attr: "CSS 属性",
  xpath: "XPath",
  json: "JSON",
  regex: "正则",
  between: "文本截取",
  constant: "固定值",
  canonical: "Canonical",
};
const METHOD_PLACEHOLDERS = {
  css: "h1.entry-title",
  css_attr: "img.cover@src（选择器@属性）",
  xpath: "//h1[contains(@class,'entry-title')]",
  json: "$.headline",
  regex: "^(.*?)\\s*\\|.*$",
  between: "作者：|发布时间",
  constant: "固定文本",
  canonical: "link[rel=\"canonical\"]@href",
};
const TYPE_LABELS = { text: "文本", number: "数字", date: "日期", url: "URL", html: "HTML", list: "多值列表" };

const OP_CATALOG = [
  {
    name: "基础处理",
    items: [
      { op: "trim", label: "去首尾空白", desc: "删除值两端的空格和换行" },
      { op: "collapse_whitespace", label: "合并空白", desc: "连续空白合并为一个空格" },
      { op: "strip_prefix", label: "去掉前缀", desc: "删除一个匹配的前缀", param: "要去掉的前缀" },
      { op: "strip_suffix", label: "去掉后缀", desc: "删除一个匹配的后缀", param: "要去掉的后缀，如  | Atelier Nord" },
      { op: "prefix", label: "添加前缀", desc: "在非空值前添加文本", param: "前缀文本" },
      { op: "suffix", label: "添加后缀", desc: "在非空值后添加文本", param: "后缀文本" },
      { op: "replace_literals", label: "字面量替换", desc: "按固定映射替换文本", param: "旧文本 → 新文本" },
      { op: "regex_replace", label: "正则替换", desc: "用正则替换或捕获分组", param: "正则表达式" },
      { op: "accept_if", label: "条件接受", desc: "未命中正则时继续下一个来源", param: "正则表达式" },
      { op: "reject_if", label: "条件拒绝", desc: "命中正则时继续下一个来源", param: "正则表达式" },
    ],
  },
  {
    name: "结构与校验",
    items: [
      { op: "html_to_text", label: "HTML 转文本", desc: "安全移除标签，保留文字" },
      { op: "clean_description", label: "HTML 清洗", desc: "按白名单清洗 HTML，保留安全标签" },
      { op: "decode_entities", label: "实体解码", desc: "解码 HTML 实体" },
      { op: "max_length", label: "最大长度", desc: "超长时拒绝该来源并继续尝试", param: "最大字符数" },
      { op: "unicode_unescape", label: "Unicode 解码", desc: "解码 \\uXXXX 转义", experimental: true },
      { op: "json_path", label: "JSON 路径", desc: "从字段内的 JSON 字符串取值", param: "JSON 路径，如 $.title", experimental: true },
      { op: "html_fragment", label: "HTML 片段选择", desc: "在字段 HTML 内再选元素", param: "片段选择器", experimental: true },
    ],
  },
  {
    name: "组合引用",
    items: [
      { op: "field_ref", label: "引用中间字段", desc: "把中间字段的值拼入当前字段", param: "中间字段键名", experimental: true },
      { op: "default_if_empty", label: "空值默认", desc: "为空时使用固定默认文本", param: "默认文本", experimental: true },
      { op: "map_values", label: "值映射", desc: "把来源值映射为目标值", param: "源值 → 目标值", experimental: true },
    ],
  },
  {
    name: "实验性扩展",
    items: [
      { op: "python_postprocess", label: "Python 记录级后处理", desc: "规则包内独立脚本文件，子进程按条记录运行", experimental: true, danger: true },
      { op: "http_request", label: "HTTP 请求", desc: "在规则中发起额外请求，破坏确定性", experimental: true, danger: true },
      { op: "ai_extract", label: "AI 提取", desc: "运行期调用模型提取，结果不可复现", experimental: true, danger: true },
      { op: "random_insert", label: "随机插入", desc: "破坏可复现性，仅作研究占位", experimental: true, danger: true },
    ],
  },
];
const OP_BY_NAME = new Map(OP_CATALOG.flatMap((g) => g.items.map((i) => [i.op, i])));
const KNOWN_TRANSFORMS = new Set([
  "trim", "collapse_whitespace", "strip_prefix", "strip_suffix", "prefix", "suffix",
  "replace_literals", "regex_replace", "accept_if", "reject_if",
  "html_to_text", "clean_description", "decode_entities", "max_length",
]);

let seq = 1000;
const uid = (p) => `${p}${++seq}`;
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
function esc(v) {
  return String(v ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}
function icon(name) { return `<svg class="icon" aria-hidden="true"><use href="#i-${name}"/></svg>`; }
function nowHM() { const d = new Date(); return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`; }
function nowHMS() { const d = new Date(); return `${nowHM()}:${String(d.getSeconds()).padStart(2, "0")}.${String(d.getMilliseconds()).padStart(3, "0")}`; }

function src(method, selector) { return { id: uid("s"), method, selector: selector || "", result: null }; }
function pipe(op, param, extra) {
  const def = OP_BY_NAME.get(op);
  return { id: uid("p"), op, label: def?.label || op, param: param || "", enabled: true, experimental: !!(extra?.experimental ?? def?.experimental) };
}
function F(o) {
  return {
    id: o.id, label: o.label, key: o.key, group: o.group || "output",
    type: o.type || "text", required: !!o.required, multiple: !!o.multiple,
    outputName: o.outputName ?? o.key, el: o.el || null,
    value: o.value || "", status: o.status || "ok",
    sources: o.sources || [], pipeline: o.pipeline || [],
  };
}

function customBlueprint() {
  return [
    F({ id: "f_title", label: "标题", key: "title", required: true, el: "title", value: "Matières et lumière : notre journal 2026",
      sources: [src("css", "h1.entry-title"), src("xpath", "//h1[contains(@class,'entry-title')]")],
      pipeline: [pipe("trim"), pipe("strip_suffix", " | Atelier Nord")] }),
    F({ id: "f_author", label: "作者", key: "author", el: "author", value: "Camille Martin",
      sources: [src("css", ".byline .author"), src("json", "$.author")], pipeline: [pipe("trim")] }),
    F({ id: "f_date", label: "发布时间", key: "published_at", type: "date", el: "date", value: "2026-12-08",
      sources: [src("css_attr", "time.entry-date@datetime")], pipeline: [pipe("trim")] }),
    F({ id: "f_body", label: "正文", key: "body_html", type: "html", el: "body", value: "La lumière naturelle révèle la matière : le lin brut, la laine…", status: "warn",
      sources: [src("css", "article.entry-content")], pipeline: [pipe("clean_description"), pipe("decode_entities")] }),
    F({ id: "f_tags", label: "标签", key: "tags", type: "list", multiple: true, el: "tags", value: "设计、工艺、材料",
      sources: [src("css", ".entry-tags a")], pipeline: [pipe("trim")] }),
    F({ id: "f_source", label: "来源链接", key: "source_url", type: "url", required: true, el: "source", value: "https://atelier-nord.fr/journal/matieres-et-lumiere",
      sources: [src("canonical", 'link[rel="canonical"]@href')], pipeline: [pipe("trim")] }),
    F({ id: "f_section", label: "栏目", key: "_section", group: "helper", el: "section", value: "Journal",
      sources: [src("css", ".crumb .current")], pipeline: [pipe("trim")] }),
  ];
}
function articleBlueprint() {
  return [
    F({ id: "a_headline", label: "标题", key: "headline", required: true, el: "title", value: "Matières et lumière",
      sources: [src("css", "h1.post-title"), src("css", "h1")], pipeline: [pipe("trim")] }),
    F({ id: "a_dek", label: "导语", key: "subtitle", el: "subtitle", value: "—", status: "muted",
      sources: [src("css", ".post-dek")], pipeline: [pipe("trim")] }),
    F({ id: "a_author", label: "作者", key: "author", el: "author", value: "Camille Martin",
      sources: [src("css", ".post-meta .author")], pipeline: [pipe("trim")] }),
    F({ id: "a_date", label: "发布时间", key: "publish_date", type: "date", el: "date", value: "2026-12-08",
      sources: [src("css_attr", "time.post-date@datetime")], pipeline: [pipe("trim")] }),
    F({ id: "a_body", label: "正文", key: "body_html", type: "html", required: true, el: "body", value: "La lumière naturelle révèle la matière : le lin brut, la laine mérinos…",
      sources: [src("css", ".post-content")], pipeline: [pipe("clean_description")] }),
    F({ id: "a_cover", label: "封面图", key: "cover_image", type: "url", el: "cover", value: "—", status: "muted",
      sources: [src("css_attr", "img.cover@src")], pipeline: [pipe("trim")] }),
    F({ id: "a_tags", label: "标签", key: "tags", type: "list", multiple: true, el: "tags", value: "设计、工艺",
      sources: [src("css", ".post-tags a")], pipeline: [pipe("trim")] }),
    F({ id: "a_readtime", label: "阅读时长", key: "_reading_time", group: "helper", type: "number", value: "4 分钟",
      sources: [src("json", "$.readingTimeMinutes")], pipeline: [pipe("suffix", " 分钟")] }),
  ];
}
function productBlueprint() {
  return [
    F({ id: "p_name", label: "商品名称", key: "name", required: true, el: "name", value: "Jersey bio rayé — Bleu nuit",
      sources: [src("css", "h1.product-title"), src("xpath", "//h1[contains(@class,'product-title')]")],
      pipeline: [pipe("trim"), pipe("strip_suffix", " | Atelier Nord")] }),
    F({ id: "p_price", label: "价格", key: "price", type: "number", required: true, el: "price", value: "29,90 €",
      sources: [src("css", ".pi_price"), src("json", "$.offers.price")], pipeline: [pipe("trim")] }),
    F({ id: "p_currency", label: "币种", key: "currency", required: true, el: "currency", value: "EUR",
      sources: [src("css", ".pi_currency"), src("json", "$.offers.priceCurrency")], pipeline: [pipe("trim")] }),
    F({ id: "p_image", label: "主图", key: "image", type: "url", required: true, el: "image", value: "https://atelier-nord.fr/img/jersey-bio.jpg",
      sources: [src("css_attr", "img.main-image@src")], pipeline: [pipe("trim")] }),
    F({ id: "p_desc", label: "描述", key: "description", type: "html", el: "description", value: "Jersey de coton bio, coupe droite, col rond…",
      sources: [src("css", ".product-description")], pipeline: [pipe("clean_description")] }),
    F({ id: "p_category", label: "分类", key: "category", el: "category", value: "Femme > Hauts > T-shirts",
      sources: [src("css", ".crumb .current"), src("css", ".crumb")], pipeline: [pipe("trim")] }),
    F({ id: "p_brand", label: "品牌", key: "brand", el: "brand", value: "Atelier Nord",
      sources: [src("css", ".brand-name")], pipeline: [pipe("trim")] }),
    F({ id: "p_attrs", label: "属性", key: "attributes", el: "attributes", value: "—", status: "warn",
      sources: [src("css", ".options-table")], pipeline: [pipe("html_to_text")] }),
    F({ id: "p_source", label: "商品页链接", key: "source_url", type: "url", required: true, el: "source", value: "https://atelier-nord.fr/produits/jersey-bio-raye",
      sources: [src("canonical", 'link[rel="canonical"]@href')], pipeline: [pipe("trim")] }),
    F({ id: "p_pricetext", label: "价格原文", key: "_price_text", group: "helper", el: null, value: "29,90 €",
      sources: [src("css", ".pi_price")], pipeline: [] }),
  ];
}

const LIST_ROWS = {
  custom: [
    { title: "Matières et lumière : notre journal 2026", url: "/journal/matieres-et-lumiere", date: "2026-12-08", author: "Camille Martin", summary: "La lumière naturelle révèle la matière : le lin brut, la laine mérinos…" },
    { title: "Atelier Nord — coulisses de l'atelier", url: "/journal/coulisses-atelier", date: "2026-11-27", author: "Léa Fontaine", summary: "Une visite des ateliers de tissage, entre métiers anciens et gestes précis." },
    { title: "Journal — hiver 2026", url: "/journal/hiver-2026", date: "2026-11-19", author: "Camille Martin", summary: "Les nouvelles pièces arrivent : maille, denim brut et draps de lin lavé." },
  ],
  article: [
    { title: "Matières et lumière", url: "/journal/matieres-et-lumiere", date: "2026-12-08", author: "Camille Martin", summary: "La lumière naturelle révèle la matière : le lin brut, la laine mérinos…" },
    { title: "Coulisses de l'atelier", url: "/journal/coulisses-atelier", date: "2026-11-27", author: "Léa Fontaine", summary: "Une visite des ateliers de tissage, entre métiers anciens et gestes précis." },
    { title: "Hiver 2026", url: "/journal/hiver-2026", date: "2026-11-19", author: "Camille Martin", summary: "Les nouvelles pièces arrivent : maille, denim brut et draps de lin lavé." },
  ],
  product: [
    { title: "Jersey bio rayé — Bleu nuit", url: "/produits/jersey-bio-raye", date: "29,90 €", author: "Atelier Nord", summary: "Jersey de coton bio, coupe droite…" },
    { title: "Pantalon lin lavé — Craie", url: "/produits/pantalon-lin-craie", date: "79,00 €", author: "Atelier Nord", summary: "Lin lavé européen, taille haute…" },
    { title: "Pull maille mérinos — Écorce", url: "/produits/pull-merinos-ecorce", date: "119,00 €", author: "Atelier Nord", summary: "Laine mérinos extra-fine, tricot… " },
  ],
};
const SAMPLE_URLS = {
  custom: { single: "https://atelier-nord.fr/journal/matieres-et-lumiere", list: "https://atelier-nord.fr/journal" },
  article: { single: "https://atelier-nord.fr/journal/matieres-et-lumiere", list: "https://atelier-nord.fr/journal" },
  product: { single: "https://atelier-nord.fr/produits/jersey-bio-raye", list: "https://atelier-nord.fr/produits" },
};

const state = {
  preset: "custom",
  recordMode: "single",
  blueprints: { custom: customBlueprint(), article: articleBlueprint(), product: productBlueprint() },
  selectedId: "f_title",
  experimental: false,
  dirty: false,
  pickMode: false,
  previewTab: "page",
  drawerTab: "report",
  drawerOpen: false,
  fetchedAt: "10:22",
  lastValidated: null,
  rowSelector: "article.entry-card",
  pagination: "page_param",
  targetPattern: "^/journal/[a-z0-9-]+$",
  savedVersion: 1,
  query: "",
  pendingExperimentalOp: null,
  logs: [
    { time: "10:22:04.118", kind: "GET", text: "https://atelier-nord.fr/journal/matieres-et-lumiere · 200 · static · 1.8s" },
    { time: "10:22:04.126", kind: "EXTRACT", text: "title · css_text · 1 处匹配" },
    { time: "10:22:04.131", kind: "WARN", text: "body_html · 图片说明未合并 · partial" },
    { time: "10:22:04.132", kind: "DONE", text: "preview only · 0 writes · 0 task records" },
  ],
};

const currentFields = () => state.blueprints[state.preset];
const outputFields = () => currentFields().filter((f) => f.group === "output");
const helperFields = () => currentFields().filter((f) => f.group === "helper");
function selectedField() {
  return currentFields().find((f) => f.id === state.selectedId) || currentFields()[0];
}
const STATUS_BADGE = { ok: ["success", "已命中"], warn: ["warning", "需检查"], muted: ["neutral", "未命中"] };
function statusBadge(s) { const [c, t] = STATUS_BADGE[s] || STATUS_BADGE.muted; return `<span class="badge ${c}">${t}</span>`; }
function statusText(s) { return { ok: "上次样本命中", warn: "上次样本有警告", muted: "上次样本未命中" }[s] || "未测试"; }

let toastTimer = null;
function toast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 2600);
}
function markDirty() {
  state.dirty = true;
  const el = $("#draftState");
  el.classList.remove("saved");
  $("#draftStateText").textContent = "草稿 · 未保存更改";
}
function setSaved(text) {
  state.dirty = false;
  const el = $("#draftState");
  el.classList.add("saved");
  $("#draftStateText").textContent = text;
}

/* ---------- validation (single source for tab, drawer, publish) ---------- */
function computeValidation() {
  const outs = outputFields();
  const helpers = helperFields();
  const required = outs.filter((f) => f.required);
  const noSource = outs.filter((f) => !f.sources.length || !f.sources[0].selector.trim());
  const blocks = [];
  const warns = [];
  const checks = [];
  const add = (level, title, desc, fieldId) => {
    checks.push({ level, title, desc, fieldId });
    if (level === "block") blocks.push({ title, desc, fieldId });
    if (level === "warn") warns.push({ title, desc, fieldId });
  };
  add("ok", "样本页面", `${state.fetchedAt} 抓取 HTTP 200 · 静态引擎 · 示例数据`);

  const reqMiss = required.filter((f) => f.status === "muted");
  const reqWarn = required.filter((f) => f.status === "warn");
  if (reqMiss.length) add("block", "必填字段", `未命中：${reqMiss.map((f) => f.label).join("、")}。补来源或在页面上点选元素。`, reqMiss[0].id);
  else if (reqWarn.length) add("warn", "必填字段", `有警告：${reqWarn.map((f) => f.label).join("、")}。`, reqWarn[0].id);
  else add("ok", "必填字段", `必填 ${required.length} 个全部命中`);

  const optIssues = outs.filter((f) => !f.required && f.status !== "ok");
  if (optIssues.length) {
    const desc = optIssues.map((f) => `${f.label}（${f.status === "warn" ? "需检查" : "未命中"}）`).join("、");
    add("warn", "可选字段", `${desc}：不阻断保存，正式运行前建议补齐或确认该页确实没有此内容。`, optIssues[0].id);
  }

  if (noSource.length) add("block", "来源链", `没有可用来源：${noSource.map((f) => f.label).join("、")}。`, noSource[0].id);
  else add("ok", "来源链", "每个输出字段至少一条来源，按顺序尝试，空值不算命中");

  const names = outs.map((f) => f.outputName || f.key);
  const dup = names.filter((n, i) => names.indexOf(n) !== i);
  const multi = outs.filter((f) => f.multiple);
  if (dup.length) add("block", "输出映射", `输出列名重复：${[...new Set(dup)].join("、")}。`, outs.find((f) => f.outputName === dup[0])?.id);
  else if (multi.length) add("warn", "输出映射", `多值字段：${multi.map((f) => f.label).join("、")}。导出前确认分隔符（当前默认「；」）。`, multi[0].id);
  else add("ok", "输出映射", `输出 ${outs.length} 列，列名无重复，顺序即字段蓝图顺序`);

  const types = [...new Set(outs.map((f) => TYPE_LABELS[f.type] || f.type))];
  add("ok", "字段类型", `按类型校验：${types.join("、")} · ${state.preset === "product" ? "商品预设另走现有 9 列口径" : "通用模板只按字段类型与必填校验"}`);

  const expOps = currentFields().flatMap((f) => f.pipeline.filter((p) => p.enabled && (p.experimental || !KNOWN_TRANSFORMS.has(p.op))).map((p) => `${f.label}：${p.label}`));
  if (expOps.length) add("warn", "实验性处理", `${expOps.length} 项启用中（${expOps.slice(0, 3).join("；")}）。发布留在候选并单独确认。`);
  else add("muted", "实验性处理", "当前没有启用实验性处理");

  add("ok", "中间字段", `${helpers.length} 个中间字段只供组合引用，不进入最终输出`, helpers[0]?.id);
  return { checks, blocks, warns, requiredTotal: required.length, requiredOk: required.filter((f) => f.status === "ok").length, outputCount: outs.length, expCount: expOps.length };
}
function updateHealth() {
  const v = computeValidation();
  const outs = outputFields();
  const ok = outs.filter((f) => f.status === "ok").length;
  $("#healthSummary").textContent = `必填 ${v.requiredOk}/${v.requiredTotal} · 命中 ${ok}/${outs.length} · 警告 ${v.warns.length + v.blocks.length}`;
  const badge = $("#validationBadge");
  if (v.blocks.length) { badge.textContent = `${v.blocks.length} 阻断`; badge.className = "tab-badge bad"; }
  else if (v.warns.length) { badge.textContent = `${v.warns.length} 警告`; badge.className = "tab-badge warn"; }
  else { badge.textContent = "通过"; badge.className = "tab-badge ok"; }
  return v;
}

/* ---------- record card ---------- */
function renderRecordCard() {
  const host = $("#recordCard");
  if (state.recordMode === "single") {
    host.innerHTML = `
      <div class="record-card-head"><h2>记录边界</h2><span class="badge info">单记录</span></div>
      <label class="form-field"><span>目标页规则（正则）</span>
        <input class="input mono" id="targetPattern" value="${esc(state.targetPattern)}" spellcheck="false" aria-label="目标页规则"></label>
      <p class="record-note">当前页面生成 1 条记录，字段在整页范围内提取。列表页在入口发现阶段切到“多记录”。</p>`;
  } else {
    host.innerHTML = `
      <div class="record-card-head"><h2>记录边界</h2><span class="badge info">多记录</span></div>
      <label class="form-field"><span>行选择器（一条行 = 一条记录）</span>
        <input class="input mono" id="rowSelector" value="${esc(state.rowSelector)}" spellcheck="false" aria-label="行选择器"></label>
      <div class="record-form-grid">
        <label class="form-field"><span>分页方式</span>
          <select class="input" id="paginationSelect" aria-label="分页方式">
            <option value="none" ${state.pagination === "none" ? "selected" : ""}>无分页</option>
            <option value="page_param" ${state.pagination === "page_param" ? "selected" : ""}>?page=N</option>
            <option value="next_link" ${state.pagination === "next_link" ? "selected" : ""}>下一页链接</option>
          </select></label>
        <label class="form-field"><span>样本命中行数</span>
          <input class="input" value="${LIST_ROWS[state.preset].length} 条（示例）" disabled aria-label="样本命中行数"></label>
      </div>
      <p class="record-note">字段在行内相对提取；当前显示首行作用范围，同一规则作用于每一行。</p>`;
  }
}

/* ---------- field list ---------- */
function renderFieldList() {
  const host = $("#fieldList");
  const q = state.query.trim().toLowerCase();
  const visible = currentFields().filter((f) => !q || `${f.label} ${f.key} ${f.outputName}`.toLowerCase().includes(q));
  const groups = [
    ["output", "输出字段", `${outputFields().length} 列`],
    ["helper", "中间字段", "不进入输出"],
  ];
  let html = "";
  for (const [g, title, note] of groups) {
    const items = visible.filter((f) => f.group === g);
    if (!items.length) continue;
    html += `<div class="field-group"><div class="field-group-head"><span>${title}</span><span>${note}</span></div>`;
    for (const f of items) {
      html += `<button type="button" class="field-row ${f.id === selectedField().id ? "active" : ""}" data-field-id="${f.id}" aria-current="${f.id === selectedField().id}">
        <span class="status-dot ${f.status}"></span>
        <span class="field-main"><strong>${esc(f.label)}</strong><small>${esc(f.key)}${f.group === "helper" ? "" : ` → ${esc(f.outputName || f.key)}`}</small></span>
        <span class="field-flags"><span class="type-chip">${esc(TYPE_LABELS[f.type] || f.type)}</span>${f.required ? '<span class="req-flag" title="必填">*</span>' : ""}</span>
      </button>`;
    }
    html += `</div>`;
  }
  host.innerHTML = html || `<div class="field-empty">没有匹配的字段<br>换个关键词，或点击＋添加。</div>`;
  $("#fieldCount").textContent = String(currentFields().length);
  const outs = outputFields();
  $("#fieldFoot").innerHTML = `<span class="status-dot ok"></span>命中 ${outs.filter((f) => f.status === "ok").length}
    <span class="status-dot warn"></span>警告 ${outs.filter((f) => f.status === "warn").length}
    <span class="status-dot muted"></span>未命中 ${outs.filter((f) => f.status === "muted").length}`;
}

/* ---------- field editor ---------- */
function methodOptions(current) {
  return Object.entries(METHOD_LABELS).map(([k, label]) => `<option value="${k}" ${k === current ? "selected" : ""}>${label}</option>`).join("");
}
function typeOptions(current) {
  return Object.entries(TYPE_LABELS).map(([k, label]) => `<option value="${k}" ${k === current ? "selected" : ""}>${label}</option>`).join("");
}
function sourceRows(field) {
  if (!field.sources.length) return `<div class="empty-row">还没有来源 — 添加一条来源后才能测试这个字段。</div>`;
  return `<div class="source-list">${field.sources.map((s, i) => `
    <div class="source-row ${i === 0 ? "primary" : ""}">
      <span class="row-index">${i + 1}</span>
      <select class="input method-select" data-source="${i}" data-prop="method" aria-label="第 ${i + 1} 个来源的提取方式">${methodOptions(s.method)}</select>
      <input class="input selector-input" data-source="${i}" data-prop="selector" value="${esc(s.selector)}" placeholder="${esc(METHOD_PLACEHOLDERS[s.method] || "")}" spellcheck="false" aria-label="第 ${i + 1} 个来源的选择器">
      ${i === 0 ? '<span class="badge info">主来源</span>' : ""}
      <span class="row-actions">
        <button class="btn secondary small" type="button" data-act="test-source" data-index="${i}">${icon("play")}测试</button>
        <button class="icon-btn small-btn" type="button" data-act="move-source-up" data-index="${i}" aria-label="上移来源" ${i === 0 ? "disabled" : ""}>${icon("arrow-up")}</button>
        <button class="icon-btn small-btn" type="button" data-act="move-source-down" data-index="${i}" aria-label="下移来源" ${i === field.sources.length - 1 ? "disabled" : ""}>${icon("arrow-down")}</button>
        <button class="icon-btn small-btn" type="button" data-act="delete-source" data-index="${i}" aria-label="删除来源">${icon("trash")}</button>
      </span>
      ${s.result ? `<div class="source-result ${s.result.count ? "ok" : "bad"}"><span>${s.result.count ? `命中 ${s.result.count} 处` : "无匹配（空值）"}</span>${s.result.count ? `<code>${esc(s.result.value)}</code>` : "<span>将尝试下一个来源</span>"}</div>` : ""}
    </div>`).join("")}</div>`;
}
function pipelineRows(field) {
  if (!field.pipeline.length) return `<div class="empty-row">还没有处理步骤 — 提取到的原文将直接进入输出校验。</div>`;
  return `<div class="pipeline-list">${field.pipeline.map((p, i) => `
    <div class="pipeline-row ${p.enabled ? "" : "disabled"}" data-op-row="${i}">
      <span class="row-index">${i + 1}</span>
      <label class="op-toggle"><input type="checkbox" data-op="${i}" data-prop="enabled" ${p.enabled ? "checked" : ""} aria-label="启用${esc(p.label)}">启用</label>
      <span class="op-label">${esc(p.label)}</span>
      ${p.experimental ? '<span class="badge warning">实验</span>' : ""}
      ${OP_BY_NAME.get(p.op)?.param
        ? `<input class="input op-param" data-op="${i}" data-prop="param" value="${esc(p.param)}" placeholder="${esc(OP_BY_NAME.get(p.op).param)}" aria-label="${esc(p.label)}参数">`
        : `<span class="hint">无参数</span>`}
      <span class="row-actions">
        <button class="icon-btn small-btn" type="button" data-act="move-op-up" data-index="${i}" aria-label="上移处理" ${i === 0 ? "disabled" : ""}>${icon("arrow-up")}</button>
        <button class="icon-btn small-btn" type="button" data-act="move-op-down" data-index="${i}" aria-label="下移处理" ${i === field.pipeline.length - 1 ? "disabled" : ""}>${icon("arrow-down")}</button>
        <button class="icon-btn small-btn" type="button" data-act="delete-op" data-index="${i}" aria-label="删除处理">${icon("trash")}</button>
      </span>
    </div>`).join("")}</div>`;
}
function renderFieldEditor() {
  const host = $("#fieldEditor");
  const field = selectedField();
  const isHelper = field.group === "helper";
  const isProduct = state.preset === "product";
  const hitSource = field.sources.find((s) => s.result?.count > 0) || field.sources[0];
  const expEnabled = field.pipeline.filter((p) => p.enabled && p.experimental).length;
  host.innerHTML = `
    <div class="field-head">
      <div class="field-head-top">
        <div>
          <div class="field-kicker">${isHelper ? "中间字段" : "输出字段"}${field.required ? " · 必填" : isHelper ? " · 不进入输出" : " · 可选"}${field.multiple ? " · 多值" : ""}</div>
          <h2>${esc(field.label)}<code>${esc(field.key)}</code></h2>
          <p class="field-sub">${hitSource ? `${esc(METHOD_LABELS[hitSource.method] || hitSource.method)} · ${esc(hitSource.selector || "（未填写）")}` : "没有来源"} · ${esc(TYPE_LABELS[field.type] || field.type)} · ${statusText(field.status)}</p>
        </div>
        <div class="field-head-actions">
          <button class="btn secondary small" type="button" data-act="test-field">${icon("play")}测试字段</button>
          <button class="btn danger-ghost small" type="button" data-act="delete-field">${icon("trash")}删除</button>
        </div>
      </div>
      <div class="field-attr-grid">
        <label class="form-field"><span>字段名</span><input class="input" data-field-prop="label" value="${esc(field.label)}" aria-label="字段名"></label>
        <label class="form-field"><span>键名</span><input class="input mono" data-field-prop="key" value="${esc(field.key)}" spellcheck="false" aria-label="字段键名"></label>
        <label class="form-field"><span>类型</span><select class="input" data-field-prop="type" aria-label="字段类型">${typeOptions(field.type)}</select></label>
      </div>
      <div class="field-flags-row">
        <label class="flag-check ${isHelper ? "disabled" : ""}"><input type="checkbox" data-field-prop="required" ${field.required ? "checked" : ""} ${isHelper ? "disabled title='中间字段不能设为必填'" : ""}>必填（验证时检查命中）</label>
        <label class="flag-check"><input type="checkbox" data-field-prop="multiple" ${field.multiple ? "checked" : ""}>多值（一次提取多项）</label>
        <label class="flag-check ${isProduct && !isHelper ? "disabled" : ""}"><input type="checkbox" data-field-prop="include" ${!isHelper ? "checked" : ""} ${isProduct && !isHelper ? "disabled title='商品预设的 9 列固定，不能取消'" : ""}>进入最终输出</label>
        <label class="form-field" style="flex:1 1 180px;margin-top:0"><span>输出列名</span><input class="input mono" data-field-prop="outputName" value="${esc(field.outputName || field.key)}" ${isHelper ? "disabled" : ""} placeholder="${isHelper ? "不输出" : esc(field.key)}" spellcheck="false" aria-label="输出列名"></label>
      </div>
      ${isHelper ? '<p class="pipeline-note">中间字段只保存命名中间值，供组合类处理引用，不进入最终输出，也不能设为必填。</p>' : ""}
    </div>
    <div class="editor-scroll" data-scroll-region tabindex="0" role="region" aria-label="字段详细编辑（可滚动）">
      <section class="editor-section">
        <div class="section-head"><h3>来源链</h3><div class="section-actions"><span class="hint">按顺序尝试，命中即停</span>
          <button class="btn secondary small" type="button" data-act="add-source">${icon("plus")}添加来源</button></div></div>
        ${sourceRows(field)}
        <p class="pipeline-note">第一个来源为空、被拒绝或处理成空时继续下一个；测试只在样本上运行，不写任务和结果。</p>
      </section>
      <section class="editor-section">
        <div class="section-head"><h3>处理链</h3><div class="section-actions"><span class="hint">按顺序执行，停用项不运行</span>
          <button class="btn secondary small" type="button" data-act="add-op" data-reach="add-op">${icon("plus")}添加处理</button></div></div>
        ${pipelineRows(field)}
        ${expEnabled ? '<div class="notice warning"><svg class="icon"><use href="#i-alert"/></svg><div><strong>含实验性处理。</strong><span>发布时单独确认；默认路径不执行，正式规则需单独评审。</span></div></div>' : ""}
        <p class="pipeline-note">${isProduct ? "商品预设的价格、币种、属性仍由现有商品数据标准校验，字段处理不能绕过。" : "处理结果仍要通过字段类型、必填和输出列校验；实验性处理会在验证中单独提示。"}</p>
      </section>
      <section class="editor-section">
        <div class="section-head"><h3>样本值</h3></div>
        <div class="value-box">
          <p class="value-text">${field.value ? esc(field.value) : "（样本无值）"}</p>
          <p class="value-meta">${hitSource ? `来源 ${esc(METHOD_LABELS[hitSource.method] || hitSource.method)} · ${esc(hitSource.selector || "未填写")}` : "没有来源"} · 类型 ${esc(TYPE_LABELS[field.type] || field.type)}${field.required ? " · 必填" : ""}${field.multiple ? " · 多值" : ""}</p>
        </div>
      </section>
    </div>`;
}
function renderEditorPreservingScroll() {
  const sc = $("#fieldEditor .editor-scroll");
  const top = sc ? sc.scrollTop : 0;
  renderFieldEditor();
  const sc2 = $("#fieldEditor .editor-scroll");
  if (sc2) sc2.scrollTop = top;
}

/* ---------- sample page preview ---------- */
function boundInfo(elKey) {
  const sel = selectedField();
  if (sel.el === elKey) return { cls: "bound-selected", chip: `<span class="el-chip">${esc(sel.key)}</span>` };
  if (currentFields().some((f) => f.el === elKey)) return { cls: "bound-other", chip: "" };
  return { cls: "", chip: "" };
}
function pageEl(elKey, selector, method, inner) {
  const b = boundInfo(elKey);
  return `<button type="button" class="page-el ${b.cls}" data-el="${elKey}" data-selector="${esc(selector)}" data-method="${esc(method)}" title="${esc(selector)}">${inner}${b.chip}</button>`;
}
function browserBar() {
  const url = ($("#sampleUrl")?.value || SAMPLE_URLS[state.preset][state.recordMode]).trim();
  return `<div class="browser-bar" aria-hidden="true"><span class="dot3"></span><span class="dot3"></span><span class="dot3"></span><code>${esc(url)}</code></div>`;
}
function detailPageHTML() {
  const a = state.preset === "article";
  const titleSel = a ? "h1.post-title" : "h1.entry-title";
  const authorSel = a ? ".post-meta .author" : ".byline .author";
  return `${browserBar()}<div class="fake-page">
    <p class="crumb">Journal ／ ${pageEl("section", a ? ".post-crumb .current" : ".crumb .current", "css", "Matieres et lumière")}</p>
    ${pageEl("title", titleSel, "css", `<h1>Matières et lumière : notre journal 2026</h1>`)}
    ${a ? pageEl("subtitle", ".post-dek", "css", `<p>Comment la lumière naturelle révèle la matière, du lin brut à la laine mérinos.</p>`) : ""}
    <div class="byline">
      <span>Par ${pageEl("author", authorSel, "css", "Camille Martin")}</span>
      <span>${pageEl("date", a ? "time.post-date@datetime" : "time.entry-date@datetime", "css_attr", "8 décembre 2026")}</span>
    </div>
    ${a ? pageEl("cover", "img.cover@src", "css_attr", `<span class="hero">封面图 img.cover</span>`) : `<div class="hero">图片 · atelier-nord.fr/img/atelier-lumiere.jpg</div>`}
    ${pageEl("body", a ? ".post-content" : "article.entry-content", "css", `<p>La lumière naturelle révèle la matière : le lin brut, la laine mérinos et le denim tissé dans nos ateliers.</p><p>Chaque pièce naît d'un geste précis, répété depuis 2012 dans notre journal de bord.</p>`)}
    ${pageEl("tags", a ? ".post-tags a" : ".entry-tags a", "css", `<span class="tag-list"><li>Design</li><li>Artisanat</li><li>Matières</li></span>`)}
    ${pageEl("source", 'link[rel="canonical"]@href', "css_attr", `<span class="canonical-note">canonical: atelier-nord.fr/journal/matieres-et-lumiere</span>`)}
  </div>`;
}
function productPageHTML() {
  return `${browserBar()}<div class="fake-page">
    <p class="crumb">Femme ／ Hauts ／ ${pageEl("category", ".crumb .current", "css", "T-shirts")}</p>
    ${pageEl("brand", ".brand-name", "css", `<p><strong>Atelier Nord</strong></p>`)}
    ${pageEl("name", "h1.product-title", "css", `<h1>Jersey bio rayé — Bleu nuit</h1>`)}
    <div class="price-row">${pageEl("price", ".pi_price", "css", `<span class="price">29,90 €</span>`)}${pageEl("currency", ".pi_currency", "css", `<span>EUR</span>`)}</div>
    ${pageEl("image", "img.main-image@src", "css_attr", `<span class="hero">主图 img.main-image</span>`)}
    ${pageEl("description", ".product-description", "css", `<p>Jersey de coton bio, coupe droite, col rond. Matière douce et respirante.</p>`)}
    ${pageEl("attributes", ".options-table", "css", `<table class="opts"><tr><td>Couleur</td><td>Taille</td></tr><tr><td>Bleu nuit</td><td>S · M · L</td></tr></table>`)}
    ${pageEl("source", 'link[rel="canonical"]@href', "css_attr", `<span class="canonical-note">canonical: atelier-nord.fr/produits/jersey-bio-raye</span>`)}
  </div>`;
}
function listPageHTML() {
  const rows = LIST_ROWS[state.preset];
  const rowSel = state.rowSelector || "article.entry-card";
  const first = rows[0];
  let firstCard = "";
  if (state.preset === "product") {
    firstCard = `<div class="fake-card">
      ${pageEl("image", `${rowSel} img.card-image@src`, "css_attr", `<span class="card-thumb">主图</span>`)}
      ${pageEl("name", `${rowSel} h2 a`, "css", `<h2>${esc(first.title)}</h2>`)}
      <div class="card-meta"><span>${pageEl("price", `${rowSel} .pi_price`, "css", esc(first.date))}</span><span>${esc(first.author)}</span></div>
      <p>${esc(first.summary)}</p></div>`;
  } else {
    firstCard = `<div class="fake-card">
      <div class="card-thumb">图片</div>
      ${pageEl("title", `${rowSel} h2 a`, "css", `<h2>${esc(first.title)}</h2>`)}
      <div class="card-meta"><span>${pageEl("author", `${rowSel} .author`, "css", esc(first.author))}</span><span>${pageEl("date", `${rowSel} time@datetime`, "css_attr", esc(first.date))}</span></div>
      ${pageEl("body", `${rowSel} p.summary`, "css", `<p>${esc(first.summary)}</p>`)}
    </div>`;
  }
  const rest = rows.slice(1).map((r) => `<div class="fake-card"><div class="card-thumb">图片</div><h2>${esc(r.title)}</h2><div class="card-meta"><span>${esc(r.author)}</span><span>${esc(r.date)}</span></div><p>${esc(r.summary)}</p></div>`).join("");
  return `${browserBar()}<div class="fake-page">
    <p class="crumb">列表页 · 命中 ${rows.length} 条示例记录 · 行选择器 <code>${esc(rowSel)}</code></p>
    ${firstCard}${rest}
  </div>`;
}
function renderPreviewPage() {
  const host = $("#pagePreview");
  host.className = state.pickMode ? "pick-on" : "";
  host.innerHTML = state.recordMode === "list" ? listPageHTML() : state.preset === "product" ? productPageHTML() : detailPageHTML();
  $("#page-viewport-note")?.remove();
  const vp = host.querySelector(".fake-page")?.parentElement;
  const note = document.createElement("p");
  note.className = "page-foot-note";
  note.id = "page-viewport-note";
  note.textContent = state.pickMode
    ? "点选模式：点击元素会把选择器填入当前选中字段的首个来源。"
    : state.recordMode === "list"
      ? "字段在每一行内相对提取；高亮仅示意首行作用范围，其余行同规则运行。"
      : "点击页面元素可选中对应字段；开启点选模式可直接把选择器写入当前字段。";
  host.appendChild(note);
  if (vp && !vp.classList.contains("page-viewport")) {
    // wrap scrolling viewport around browser bar + fake page
    const wrap = document.createElement("div");
    wrap.className = "page-viewport";
    wrap.dataset.scrollRegion = "";
    wrap.tabIndex = 0;
    wrap.setAttribute("role", "region");
    wrap.setAttribute("aria-label", "样本页面快照（可滚动）");
    host.insertBefore(wrap, host.firstChild);
    wrap.append(host.querySelector(".browser-bar"), host.querySelector(".fake-page"));
  }
}

/* ---------- values & validation tabs ---------- */
function renderValues() {
  const host = $("#valuesList");
  const selId = selectedField().id;
  const rows = outputFields().map((f) => `
    <button type="button" class="value-row ${f.id === selId ? "active" : ""}" data-field-id="${f.id}">
      <span class="status-dot ${f.status}"></span>
      <span class="value-row-main">
        <strong>${esc(f.label)} <span class="out-name">→ ${esc(f.outputName || f.key)}</span></strong>
        <span class="v">${esc(f.value || "（样本无值）")}</span>
      </span>
      ${statusBadge(f.status)}
    </button>`).join("");
  host.innerHTML = `${state.recordMode === "list" ? `<p class="list-records-note">列表页：共 ${LIST_ROWS[state.preset].length} 条示例记录，以下为首行字段值；同一规则作用于每一行。</p>` : ""}<div class="values-list">${rows}</div>`;
}
function levelIcon(level) {
  return { ok: "check", warn: "alert", block: "x", muted: "info" }[level] || "info";
}
function renderValidation() {
  const host = $("#validationPanel");
  const v = computeValidation();
  const checks = v.checks.map((c) => `
    <li><span class="check-mark ${c.level}">${icon(levelIcon(c.level))}</span>
      <div><strong>${esc(c.title)}</strong><span>${esc(c.desc)}</span>
      ${c.fieldId ? `<button class="text-action goto-field" type="button" data-goto-field="${c.fieldId}">定位字段 ${icon("chevron-right")}</button>` : ""}</div>
    </li>`).join("");
  host.innerHTML = `
    <dl class="validation-facts">
      <div><dt>必填命中</dt><dd>${v.requiredOk} / ${v.requiredTotal}</dd></div>
      <div><dt>输出字段</dt><dd>${v.outputCount}</dd></div>
      <div><dt>实验处理</dt><dd class="${v.expCount ? "warn-text" : ""}">${v.expCount}</dd></div>
    </dl>
    <ul class="check-list">${checks}</ul>
    <div class="validation-actions">
      <button class="btn secondary" type="button" id="runValidationBtn" data-reach="run-validation">${icon("check")}<span>运行完整验证</span></button>
      <button class="btn primary" type="button" id="saveCandidateFromValidation">${icon("save")}保存候选版本</button>
    </div>
    <p class="validation-meta" id="validationMeta">${state.lastValidated ? `上次验证 ${state.lastValidated} · 示例数据` : "尚未在本次编辑后验证；运行验证只在样本上试跑，不写任务。"}</p>`;
}

/* ---------- drawer ---------- */
function renderDrawer() {
  $$(".drawer-tabs [data-dtab]").forEach((b) => {
    const on = b.dataset.dtab === state.drawerTab;
    b.classList.toggle("active", on);
    b.setAttribute("aria-selected", String(on));
  });
  const body = $("#drawerBody");
  body.hidden = !state.drawerOpen;
  $("#drawerToggle").setAttribute("aria-expanded", String(state.drawerOpen));
  $("#drawerToggle").setAttribute("aria-label", state.drawerOpen ? "收起证据抽屉" : "展开证据抽屉");
  $("#drawerToggle").innerHTML = icon(state.drawerOpen ? "chevron-down" : "chevron-up");
  const hint = $("#drawerHint");
  if (!state.drawerOpen) { hint.textContent = "示例数据 · 与字段值同源"; return; }
  if (state.drawerTab === "report") {
    hint.textContent = "最近一次样本验证";
    body.innerHTML = `<div class="report-list">${computeValidation().checks.map((c) => `<div class="report-row ${c.level}">${icon(levelIcon(c.level))}<span><strong>${esc(c.title)}</strong> ${esc(c.desc)}</span></div>`).join("")}</div>`;
  } else if (state.drawerTab === "log") {
    hint.textContent = "抓取与提取事件 · 示例";
    body.innerHTML = `<div class="log-block">${state.logs.map((l) => `<div class="log-line"><span class="log-time">${esc(l.time)}</span><span class="${l.kind === "WARN" ? "log-warn" : "log-ok"}">${esc(l.kind)}</span><span>${esc(l.text)}</span></div>`).join("")}</div>`;
  } else {
    hint.textContent = "只读 · 与结构化表单同源";
    body.innerHTML = `<pre class="code-block">${esc(buildYaml())}</pre>`;
  }
}

/* ---------- YAML ---------- */
function yamlSourceLine(s, indent) {
  const p = " ".repeat(indent);
  const map = {
    css: ["css_text", `selector: ${JSON.stringify(s.selector)}`],
    css_attr: ["css_attr", (() => { const [sel, attr] = s.selector.split("@").map((x) => x.trim()); return `selector: ${JSON.stringify(sel || "")}, attr: ${JSON.stringify(attr || "")}`; })()],
    xpath: ["xpath_text", `expr: ${JSON.stringify(s.selector)}`],
    json: ["json_field", `path: ${JSON.stringify(s.selector)}`],
    regex: ["regex_extract", `pattern: ${JSON.stringify(s.selector)}`],
    between: ["between_text", `pattern: ${JSON.stringify(s.selector)}`],
    constant: ["constant", `value: ${JSON.stringify(s.selector)}`],
    canonical: ["css_attr", (() => { const [sel, attr] = s.selector.split("@").map((x) => x.trim()); return `selector: ${JSON.stringify(sel || 'link[rel="canonical"]')}, attr: ${JSON.stringify(attr || "href")}`; })()],
  };
  const [type, rest] = map[s.method] || ["css_text", `selector: ${JSON.stringify(s.selector)}`];
  return `${p}- {type: ${type}, ${rest}}`;
}
function yamlFieldLines(f, indent) {
  const p = " ".repeat(indent);
  const p2 = `${p}  `;
  const lines = [`${p}${f.key}:`];
  if (f.group === "helper") lines.push(`${p2}helper: true`);
  lines.push(`${p2}type: ${f.type}`, `${p2}required: ${f.required}`, `${p2}multiple: ${f.multiple}`);
  if (f.group !== "helper") lines.push(`${p2}output: ${JSON.stringify(f.outputName || f.key)}`);
  lines.push(`${p2}fallbacks:`);
  if (f.sources.length) f.sources.forEach((s) => lines.push(yamlSourceLine(s, indent + 4)));
  else lines.push(`${p2}  []`);
  const transforms = f.pipeline.filter((x) => x.enabled && KNOWN_TRANSFORMS.has(x.op));
  if (transforms.length) {
    lines.push(`${p2}transforms:`);
    for (const t of transforms) {
      lines.push(t.param ? `${p2}  - {op: ${t.op}, value: ${JSON.stringify(t.param)}}` : `${p2}  - {op: ${t.op}}`);
    }
  }
  return lines;
}
function buildYaml() {
  const outs = outputFields();
  const helpers = helperFields();
  const expOps = [];
  currentFields().forEach((f) => f.pipeline.forEach((x) => { if (x.enabled && (x.experimental || !KNOWN_TRANSFORMS.has(x.op))) expOps.push(`${f.key}.${x.op}`); }));
  const lines = [
    "# 通用人工采集草稿 · 实验线示例（静态原型生成，不可直接运行）",
    "# manual-v0 为建议 schema，尚未实现；商品预设在生产路径映射到现有商品 schema",
    'schema_version: "manual-v0"',
    'rule_id: "atelier-nord-manual"',
    `preset: ${state.preset}`,
    "record:",
    `  mode: ${state.recordMode === "list" ? "list" : "detail"}`,
    `  target_pattern: ${JSON.stringify(state.targetPattern)}`,
  ];
  if (state.recordMode === "list") lines.push(`  row_selector: ${JSON.stringify(state.rowSelector)}`, `  pagination: ${state.pagination}`);
  lines.push(`sample_url: ${JSON.stringify($("#sampleUrl")?.value || SAMPLE_URLS[state.preset][state.recordMode])}`, "", "fields:");
  outs.forEach((f) => lines.push(...yamlFieldLines(f, 2)));
  if (helpers.length) {
    lines.push("", "helpers:");
    helpers.forEach((f) => lines.push(...yamlFieldLines(f, 2)));
  }
  lines.push("", "output:", "  format: csv", `  columns: [${outs.map((f) => JSON.stringify(f.outputName || f.key)).join(", ")}]`);
  if (outs.some((f) => f.multiple)) lines.push('  multiple_separator: "；"');
  if (expOps.length) lines.push("", "experimental:", `  enabled: ${state.experimental}`, `  ops: [${expOps.join(", ")}]`);
  return lines.join("\n");
}

/* ---------- render all ---------- */
function renderPreviewTabs() {
  $$("[data-ptab]").forEach((b) => {
    const on = b.dataset.ptab === state.previewTab;
    b.classList.toggle("active", on);
    b.setAttribute("aria-selected", String(on));
  });
  $$("[data-ppanel]").forEach((p) => { p.hidden = p.dataset.ppanel !== state.previewTab; });
}
function renderAll() {
  renderRecordCard();
  renderFieldList();
  renderFieldEditor();
  renderPreviewPage();
  renderValues();
  renderValidation();
  renderDrawer();
  renderPreviewTabs();
  updateHealth();
}
function selectField(id) {
  state.selectedId = id;
  renderFieldList();
  renderFieldEditor();
  renderPreviewPage();
  renderValues();
}

/* ---------- add-processing menu ---------- */
const opMenu = () => $("#opMenu");
function closeOpMenu() { opMenu().hidden = true; }
function openOpMenu(anchor) {
  const menu = opMenu();
  menu.innerHTML = OP_CATALOG.map((g) => `
    <div class="op-menu-group">
      <div class="op-menu-head ${g.name.includes("实验") ? "experimental" : ""}">${esc(g.name)}${g.name.includes("实验") ? " · 默认关闭" : ""}</div>
      ${g.items.map((i) => `
        <button type="button" class="op-menu-item ${i.danger ? "danger" : ""} ${i.experimental ? "experimental" : ""}" data-op="${i.op}">
          <span class="op-icon">${icon(i.danger ? "alert" : i.experimental ? "flask" : "check")}</span>
          <span class="op-copy"><strong>${esc(i.label)}</strong><small>${esc(i.desc)}</small></span>
          ${i.experimental ? '<span class="badge warning">实验</span>' : ""}
        </button>`).join("")}
    </div>`).join("");
  menu.hidden = false;
  const r = anchor.getBoundingClientRect();
  const mw = menu.offsetWidth || 340;
  const mh = menu.offsetHeight || 300;
  menu.style.left = `${Math.max(8, Math.min(r.left, innerWidth - mw - 12))}px`;
  menu.style.top = `${r.bottom + mh > innerHeight - 8 ? Math.max(8, r.top - mh - 6) : r.bottom + 6}px`;
}
function addPipelineOp(field, def) {
  field.pipeline.push(pipe(def.op));
  markDirty();
  renderEditorPreservingScroll();
  toast(`${def.label} 已加入「${field.label}」的处理链`);
}

/* ---------- events ---------- */
function moveItem(arr, i, dir) {
  const j = i + dir;
  if (j < 0 || j >= arr.length) return false;
  [arr[i], arr[j]] = [arr[j], arr[i]];
  return true;
}

function init() {
  /* record mode + preset + sample */
  $$("[data-record-mode]").forEach((b) => b.addEventListener("click", () => {
    if (state.recordMode === b.dataset.recordMode) return;
    state.recordMode = b.dataset.recordMode;
    $$("[data-record-mode]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    $("#sampleUrl").value = SAMPLE_URLS[state.preset][state.recordMode];
    markDirty();
    renderAll();
    toast(state.recordMode === "list" ? "已切到多记录：字段按行相对提取（原型示意）。" : "已切到单记录详情页。");
  }));
  $("#presetSelect").addEventListener("change", (e) => {
    state.preset = e.target.value;
    state.selectedId = currentFields()[0].id;
    $("#sampleUrl").value = SAMPLE_URLS[state.preset][state.recordMode];
    markDirty();
    renderAll();
    toast(state.preset === "product" ? "已应用商品 9 列预设（现有口径，字段固定进入输出）。" : "已切换字段预设（原型：直接替换字段蓝图）。");
  });
  $("#sampleUrl").addEventListener("input", (e) => {
    const bar = $(".browser-bar code");
    if (bar) bar.textContent = e.target.value;
  });
  $("#fetchSample").addEventListener("click", () => {
    const btn = $("#fetchSample");
    const label = btn.querySelector("span");
    btn.disabled = true;
    label.textContent = "抓取中…";
    setTimeout(() => {
      btn.disabled = false;
      label.textContent = "抓取样本";
      state.fetchedAt = nowHM();
      state.logs.unshift({ time: nowHMS(), kind: "GET", text: `${$("#sampleUrl").value.trim()} · 200 · static` });
      $("#fetchMeta").innerHTML = `<span class="status-dot ok"></span>${state.fetchedAt} 抓取 · HTTP 200 · ${state.recordMode === "list" ? "列表页" : "详情页"} · 静态引擎`;
      renderPreviewPage();
      renderValidation();
      if (state.drawerOpen) renderDrawer();
      updateHealth();
      toast("样本已抓取（原型合成数据）：字段值与页面快照已刷新。");
    }, 650);
  });
  $("#experimentalToggle").addEventListener("change", (e) => {
    state.experimental = e.target.checked;
    markDirty();
    toast(state.experimental ? "实验能力已开启：仅草稿试用，保存候选时仍单独确认。" : "实验能力已关闭。");
    updateHealth();
  });

  /* record card inputs (delegated, card re-renders) */
  $("#recordCard").addEventListener("input", (e) => {
    if (e.target.id === "targetPattern") { state.targetPattern = e.target.value; markDirty(); }
    if (e.target.id === "rowSelector") { state.rowSelector = e.target.value; markDirty(); renderPreviewPage(); }
  });
  $("#recordCard").addEventListener("change", (e) => {
    if (e.target.id === "paginationSelect") { state.pagination = e.target.value; markDirty(); }
  });

  /* field list + search + add */
  $("#fieldSearch").addEventListener("input", (e) => { state.query = e.target.value; renderFieldList(); });
  $("#fieldList").addEventListener("click", (e) => {
    const row = e.target.closest("[data-field-id]");
    if (row) selectField(row.dataset.fieldId);
  });
  $("#addFieldBtn").addEventListener("click", () => {
    const isProduct = state.preset === "product";
    const groupSel = $("#newFieldGroup");
    groupSel.querySelector('option[value="output"]').disabled = isProduct;
    if (isProduct) groupSel.value = "helper";
    $("#fieldDialogNote").textContent = isProduct
      ? "商品预设的 9 列固定；这里只能添加中间字段。"
      : "新字段会进入当前字段蓝图，并出现在输出映射中。";
    $("#fieldDialog").showModal();
  });
  $("#fieldForm").addEventListener("submit", () => {
    const label = $("#newFieldLabel").value.trim();
    const key = $("#newFieldKey").value.trim();
    if (!label || !key) return;
    const group = $("#newFieldGroup").value;
    const f = F({
      id: uid("f_new"), label, key, group,
      type: $("#newFieldType").value,
      required: $("#newFieldRequired").checked && group !== "helper",
      multiple: $("#newFieldType").value === "list",
      value: "—", status: "muted",
      sources: [src($("#newFieldMethod").value, $("#newFieldSelector").value.trim())],
      pipeline: [pipe("trim")],
    });
    currentFields().push(f);
    state.selectedId = f.id;
    markDirty();
    renderAll();
    toast(`已添加字段「${label}」，在中栏填写来源并测试。`);
    $("#fieldForm").reset();
  });

  /* field editor (delegated; editor re-renders on actions) */
  const editor = $("#fieldEditor");
  editor.addEventListener("input", (e) => {
    const field = selectedField();
    const prop = e.target.dataset.fieldProp;
    if (prop === "label" || prop === "key" || prop === "outputName") {
      field[prop] = e.target.value;
      markDirty();
      renderFieldList();
      updateHealth();
      return;
    }
    if (e.target.dataset.source !== undefined && e.target.dataset.prop === "selector") {
      field.sources[Number(e.target.dataset.source)].selector = e.target.value;
      markDirty();
    }
    if (e.target.dataset.op !== undefined && e.target.dataset.prop === "param") {
      field.pipeline[Number(e.target.dataset.op)].param = e.target.value;
      markDirty();
    }
  });
  editor.addEventListener("change", (e) => {
    const field = selectedField();
    const prop = e.target.dataset.fieldProp;
    if (prop === "type") { field.type = e.target.value; markDirty(); renderFieldList(); renderEditorPreservingScroll(); return; }
    if (prop === "required") { field.required = e.target.checked; markDirty(); renderFieldList(); renderValues(); renderValidation(); updateHealth(); return; }
    if (prop === "multiple") { field.multiple = e.target.checked; markDirty(); renderValidation(); renderDrawer(); updateHealth(); return; }
    if (prop === "include") {
      field.group = e.target.checked ? "output" : "helper";
      if (!e.target.checked) field.required = false;
      markDirty();
      renderAll();
      return;
    }
    if (e.target.dataset.source !== undefined && e.target.dataset.prop === "method") {
      field.sources[Number(e.target.dataset.source)].method = e.target.value;
      markDirty();
      renderEditorPreservingScroll();
      return;
    }
    if (e.target.dataset.op !== undefined && e.target.dataset.prop === "enabled") {
      const row = field.pipeline[Number(e.target.dataset.op)];
      row.enabled = e.target.checked;
      markDirty();
      e.target.closest(".pipeline-row")?.classList.toggle("disabled", !row.enabled);
      renderValidation();
      updateHealth();
      return;
    }
  });
  editor.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-act]");
    if (!btn || btn.disabled) return;
    const field = selectedField();
    const act = btn.dataset.act;
    const idx = Number(btn.dataset.index ?? -1);
    if (act === "test-field") {
      if (!field.sources.length) { toast(`「${field.label}」没有来源，先添加一条来源。`); return; }
      testSource(field, 0);
      toast(field.sources[0].result?.count ? `测试完成：「${field.label}」命中 1 处。` : `测试完成：「${field.label}」无匹配，会尝试下一个来源。`);
    } else if (act === "delete-field") {
      if (currentFields().length <= 1) { toast("至少保留一个字段。"); return; }
      const i = currentFields().indexOf(field);
      currentFields().splice(i, 1);
      state.selectedId = currentFields()[Math.min(i, currentFields().length - 1)].id;
      markDirty();
      renderAll();
      toast(`已删除字段「${field.label}」。`);
    } else if (act === "add-source") {
      field.sources.push(src("css", ""));
      markDirty();
      renderEditorPreservingScroll();
      const inp = $(`#fieldEditor [data-source="${field.sources.length - 1}"][data-prop="selector"]`);
      inp?.focus();
    } else if (act === "test-source") {
      testSource(field, idx);
    } else if (act === "move-source-up" || act === "move-source-down") {
      if (moveItem(field.sources, idx, act.endsWith("up") ? -1 : 1)) { markDirty(); renderEditorPreservingScroll(); }
    } else if (act === "delete-source") {
      field.sources.splice(idx, 1);
      markDirty();
      renderEditorPreservingScroll();
      updateHealth();
    } else if (act === "add-op") {
      openOpMenu(btn);
    } else if (act === "move-op-up" || act === "move-op-down") {
      if (moveItem(field.pipeline, idx, act.endsWith("up") ? -1 : 1)) { markDirty(); renderEditorPreservingScroll(); }
    } else if (act === "delete-op") {
      field.pipeline.splice(idx, 1);
      markDirty();
      renderEditorPreservingScroll();
      renderValidation();
      updateHealth();
    }
  });
  function testSource(field, i) {
    const s = field.sources[i];
    if (!s) return;
    s.result = s.selector.trim() ? { count: 1, value: field.value || "（空）" } : { count: 0, value: "" };
    if (s.result.count > 0 && field.value && field.value !== "—") field.status = "ok";
    else if (s.result.count === 0 && i === 0) field.status = "muted";
    renderEditorPreservingScroll();
    renderFieldList();
    renderValues();
    renderValidation();
    updateHealth();
  }

  /* op menu + experimental gate */
  opMenu().addEventListener("click", (e) => {
    const item = e.target.closest("[data-op]");
    if (!item) return;
    const def = OP_BY_NAME.get(item.dataset.op);
    closeOpMenu();
    if (def.experimental && !state.experimental) {
      state.pendingExperimentalOp = def;
      $("#experimentalLead").textContent = `你正在尝试加入「${def.label}」（${def.desc}）。`;
      $("#experimentalDialog").showModal();
      return;
    }
    addPipelineOp(selectedField(), def);
  });
  document.addEventListener("click", (e) => {
    if (!opMenu().hidden && !e.target.closest("#opMenu") && !e.target.closest('[data-act="add-op"]')) closeOpMenu();
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeOpMenu(); });
  $("#enableExperimental").addEventListener("click", () => {
    state.experimental = true;
    $("#experimentalToggle").checked = true;
    markDirty();
    const def = state.pendingExperimentalOp;
    state.pendingExperimentalOp = null;
    $("#experimentalDialog").close();
    if (def) addPipelineOp(selectedField(), def);
    updateHealth();
  });

  /* preview pane */
  $$("[data-ptab]").forEach((b) => b.addEventListener("click", () => {
    state.previewTab = b.dataset.ptab;
    renderPreviewTabs();
  }));
  $("#pickModeBtn").addEventListener("click", () => {
    state.pickMode = !state.pickMode;
    $("#pickModeBtn").setAttribute("aria-pressed", String(state.pickMode));
    $("#pickHint").textContent = state.pickMode ? "点击元素写入当前字段" : "点击页面元素可选中对应字段";
    renderPreviewPage();
  });
  $("#pagePreview").addEventListener("click", (e) => {
    const el = e.target.closest("button.page-el");
    if (!el) return;
    const field = selectedField();
    if (state.pickMode) {
      if (!field.sources.length) field.sources.push(src("css", ""));
      const s0 = field.sources[0];
      s0.method = el.dataset.method || "css";
      s0.selector = el.dataset.selector || "";
      s0.result = { count: 1, value: field.value || "（已填入）" };
      field.el = el.dataset.el;
      if (field.value && field.value !== "—") field.status = "ok";
      markDirty();
      renderFieldEditor();
      renderFieldList();
      renderPreviewPage();
      renderValidation();
      updateHealth();
      toast(`已把「${el.dataset.selector}」填入「${field.label}」的首个来源。`);
    } else {
      const bound = currentFields().find((f) => f.el === el.dataset.el);
      if (bound) selectField(bound.id);
      else toast(`该元素还没有绑定字段。开启点选模式可写入「${field.label}」。`);
    }
  });
  $("#valuesList").addEventListener("click", (e) => {
    const row = e.target.closest("[data-field-id]");
    if (row) selectField(row.dataset.fieldId);
  });
  $("#validationPanel").addEventListener("click", (e) => {
    const gotoBtn = e.target.closest("[data-goto-field]");
    if (gotoBtn) { selectField(gotoBtn.dataset.gotoField); return; }
    if (e.target.closest("#runValidationBtn")) {
      const btn = $("#runValidationBtn");
      const label = btn.querySelector("span:last-child") || btn;
      btn.disabled = true;
      const old = label.textContent;
      label.textContent = "验证中…";
      setTimeout(() => {
        btn.disabled = false;
        label.textContent = old;
        state.lastValidated = nowHM();
        renderValidation();
        if (state.drawerOpen) renderDrawer();
        const v = updateHealth();
        toast(v.blocks.length ? `验证完成：${v.blocks.length} 个阻断需处理。` : `验证完成：${v.warns.length} 个警告，输出映射可用。`);
      }, 550);
      return;
    }
    if (e.target.closest("#saveCandidateFromValidation")) openPublish();
  });

  /* drawer */
  $$("[data-dtab]").forEach((b) => b.addEventListener("click", () => {
    state.drawerTab = b.dataset.dtab;
    state.drawerOpen = true;
    renderDrawer();
  }));
  $("#drawerToggle").addEventListener("click", () => {
    state.drawerOpen = !state.drawerOpen;
    renderDrawer();
  });
  $("#viewYaml").addEventListener("click", () => {
    state.drawerTab = "yaml";
    state.drawerOpen = true;
    renderDrawer();
    $("#drawerBody").scrollTop = 0;
  });

  /* publish + history + dialog closers */
  $("#saveCandidateBtn").addEventListener("click", openPublish);
  $("#confirmPublish").addEventListener("click", () => {
    state.savedVersion += 1;
    const ver = `2026.12.09-${state.savedVersion}`;
    $("#historyCurrent").textContent = ver;
    setSaved(`已保存 · 候选 ${ver}`);
    $("#publishDialog").close();
    toast(`候选版本 ${ver} 已保存（原型）。激活仍走规则版本确认。`);
  });
  $("#publishIssues").addEventListener("click", (e) => {
    const b = e.target.closest("[data-goto-field]");
    if (!b) return;
    $("#publishDialog").close();
    selectField(b.dataset.gotoField);
  });
  $("#versionHistory").addEventListener("click", () => $("#historyDialog").showModal());
  $$("dialog [data-close]").forEach((b) => b.addEventListener("click", () => b.closest("dialog").close()));

  function openPublish() {
    const v = computeValidation();
    $("#publishFieldSummary").textContent = `${v.outputCount} 个`;
    $("#publishWarnings").textContent = `${v.warns.length} 个`;
    $("#publishBlockers").textContent = `${v.blocks.length} 个`;
    const issues = [...v.blocks.map((x) => ({ ...x, level: "block" })), ...v.warns.map((x) => ({ ...x, level: "warn" }))];
    $("#publishIssues").innerHTML = issues.length
      ? issues.map((x) => `<div class="publish-issue ${x.level}">${icon(levelIcon(x.level))}<span><strong>${esc(x.title)}</strong>：${esc(x.desc)}</span>${x.fieldId ? `<button class="text-action" type="button" data-goto-field="${x.fieldId}">定位</button>` : ""}</div>`).join("")
      : `<div class="publish-issue warn">${icon("check")}<span>没有警告或阻断。</span></div>`;
    const confirm = $("#confirmPublish");
    confirm.disabled = v.blocks.length > 0;
    $("#publishFootNote").textContent = v.blocks.length
      ? `存在 ${v.blocks.length} 个阻断，先定位处理后再保存候选。`
      : "有警告仍可保存候选，激活前需处理或确认。";
    $("#publishDialog").showModal();
  }

  renderAll();
}

document.addEventListener("DOMContentLoaded", init);
