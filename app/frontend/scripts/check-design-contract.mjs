#!/usr/bin/env node
/**
 * Guards the frontend development contract (docs/120).
 *
 * New raw <table> / <select> elements in features are rejected unless the
 * exact file/pattern/count is registered in design-contract-baseline.json.
 * Existing exceptions stay visible and can only shrink; they are never silent.
 */
import { readFileSync, readdirSync, statSync, writeFileSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const featuresRoot = join(root, "src", "features");
const baselinePath = join(root, "design-contract-baseline.json");
const update = process.argv.includes("--update");

const patterns = [
  { key: "table", label: "<table>", regex: /<table\b/g },
  { key: "select", label: "<select>", regex: /<select\b/g },
];

function walk(dir) {
  const files = [];
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    const stat = statSync(path);
    if (stat.isDirectory()) {
      files.push(...walk(path));
    } else if (name.endsWith(".tsx") && !name.endsWith(".test.tsx")) {
      files.push(path);
    }
  }
  return files;
}

const current = [];
for (const file of walk(featuresRoot)) {
  const rel = relative(root, file).split(sep).join("/");
  const source = readFileSync(file, "utf8");
  for (const pattern of patterns) {
    const count = source.match(pattern.regex)?.length ?? 0;
    if (count > 0) {
      current.push({ file: rel, pattern: pattern.key, count });
    }
  }
}

let baseline;
try {
  baseline = JSON.parse(readFileSync(baselinePath, "utf8"));
} catch {
  console.error(
    `缺少 ${relative(root, baselinePath)}；首次建立基线请运行 npm run design:check -- --update`,
  );
  process.exit(1);
}

const byKey = new Map(
  (baseline.exceptions ?? []).map((item) => [`${item.file}|${item.pattern}`, item]),
);

if (update) {
  const next = current
    .map((item) => {
      const previous = byKey.get(`${item.file}|${item.pattern}`);
      return {
        ...item,
        reason: previous?.reason ?? "",
        review: previous?.review ?? "",
      };
    })
    .sort((left, right) =>
      `${left.file}|${left.pattern}`.localeCompare(`${right.file}|${right.pattern}`),
    );
  writeFileSync(
    baselinePath,
    `${JSON.stringify({ ...baseline, updated: new Date().toISOString().slice(0, 10), exceptions: next }, null, 2)}\n`,
  );
  console.log(`已更新 ${relative(root, baselinePath)}：${next.length} 条例外。`);
  process.exit(0);
}

const errors = [];
const label = new Map(patterns.map((pattern) => [pattern.key, pattern.label]));

for (const item of baseline.exceptions ?? []) {
  if (!item.reason?.trim() || !item.review?.trim()) {
    errors.push(
      `基线例外缺少原因或复审条件：${item.file}（${label.get(item.pattern) ?? item.pattern}）`,
    );
  }
}

for (const item of current) {
  const key = `${item.file}|${item.pattern}`;
  const exception = byKey.get(key);
  if (!exception) {
    errors.push(
      `新增原生 ${label.get(item.pattern) ?? item.pattern}：${item.file}（${item.count} 处）。` +
        "请改用 components/ui 的共享组件，或按 docs/120 登记例外。",
    );
  } else if (item.count > exception.count) {
    errors.push(
      `原生 ${label.get(item.pattern) ?? item.pattern} 数量增加：${item.file} ` +
        `从 ${exception.count} 增至 ${item.count}。新增处必须改用共享组件。`,
    );
  }
}

for (const exception of baseline.exceptions ?? []) {
  const key = `${exception.file}|${exception.pattern}`;
  if (!current.some((item) => `${item.file}|${item.pattern}` === key)) {
    errors.push(
      `基线例外已不存在：${exception.file}（${label.get(exception.pattern) ?? exception.pattern}）。` +
        "请运行 npm run design:check -- --update 收缩基线。",
    );
  }
}

if (errors.length > 0) {
  console.error("前端开发契约检查失败：");
  for (const message of errors) console.error(`- ${message}`);
  console.error("规则见 docs/120-前端开发契约.md。");
  process.exit(1);
}

const currentTotal = current.reduce((sum, item) => sum + item.count, 0);
console.log(
  `通过：features 中 ${currentTotal} 个原生 table/select，分布在 ${current.length} 个文件，均在基线内；未发现新增例外。`,
);
