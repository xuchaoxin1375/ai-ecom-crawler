import { existsSync } from "node:fs";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";

import { _electron as electron, expect, test } from "@playwright/test";

const home = process.env.ECOM_E2E_HOME;
const packaged = process.env.ECOM_E2E_PACKAGED;
const dataRoot = home ? path.join(home, "data") : "";
const repoApp = path.resolve(__dirname, "..", "..", "app");
const repoVenvPython = path.join(repoApp, ".venv", "Scripts", "python.exe");

test("setup page checks the environment and opens the workbench", async () => {
  test.skip(!home, "设置 ECOM_E2E_HOME 指向已安装运行环境的托管目录后运行");
  const app = await electron.launch({
    args: [path.resolve(__dirname, "..")],
    env: {
      ...process.env,
      ECOM_DESKTOP_HOME: home,
      ECOM_DESKTOP_DATA: dataRoot,
    },
  });
  const page = await app.firstWindow();
  await expect(page.getByRole("heading", { name: "运行环境检查" })).toBeVisible();
  await expect(page.getByText(/环境已就绪|可以使用，但有降级项/)).toBeVisible({
    timeout: 60_000,
  });
  const start = page.getByRole("button", { name: "启动工作台" });
  await expect(start).toBeEnabled();
  const [workbench] = await Promise.all([
    app.waitForEvent("window", { timeout: 90_000 }),
    start.click(),
  ]);
  await expect(workbench).toHaveURL(/\/workbench/, { timeout: 60_000 });
  await app.close();
});

test("setup page reuses app/.venv without installing the managed runtime", async () => {
  test.skip(
    !existsSync(repoVenvPython),
    "本机没有 app/.venv，跳过已有运行环境自动复用用例",
  );
  const emptyHome = await fs.mkdtemp(path.join(os.tmpdir(), "ecom-desktop-external-"));
  const app = await electron.launch({
    args: [path.resolve(__dirname, "..")],
    env: {
      ...process.env,
      ECOM_DESKTOP_HOME: emptyHome,
      ECOM_DESKTOP_DATA: path.join(emptyHome, "data"),
      ECOM_DESKTOP_CONFIG: path.join(emptyHome, "desktop-config.json"),
      ECOM_DESKTOP_BACKEND: repoApp,
    },
  });
  try {
    const page = await app.firstWindow();
    await expect(page.getByRole("heading", { name: "运行环境检查" })).toBeVisible();
    await expect(page.getByText(/环境已就绪|可以使用，但有降级项/)).toBeVisible({
      timeout: 60_000,
    });
    await expect(page.getByText(repoVenvPython, { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "启动工作台" })).toBeEnabled();
  } finally {
    await app.close();
    await fs.rm(emptyHome, { recursive: true, force: true });
  }
});

test("setup page saves proxy and browser download source", async () => {
  const emptyHome = await fs.mkdtemp(path.join(os.tmpdir(), "ecom-desktop-network-"));
  const configPath = path.join(emptyHome, "desktop-config.json");
  const app = await electron.launch({
    args: [path.resolve(__dirname, "..")],
    env: {
      ...process.env,
      ECOM_DESKTOP_HOME: emptyHome,
      ECOM_DESKTOP_DATA: path.join(emptyHome, "data"),
      ECOM_DESKTOP_CONFIG: configPath,
      ECOM_DESKTOP_BACKEND: repoApp,
    },
  });
  try {
    const page = await app.firstWindow();
    await page.locator("#proxy").fill("127.0.0.1:7890");
    await page.locator("#browser-download-host").fill("cdn.npmmirror.com/binaries/playwright");
    await page.locator("#save-network").click();
    await expect(page.locator("#network-status")).toContainText("网络设置已保存");
    const saved = JSON.parse(await fs.readFile(configPath, "utf8")) as {
      proxy?: string;
      browserDownloadHost?: string;
    };
    expect(saved.proxy).toBe("http://127.0.0.1:7890");
    expect(saved.browserDownloadHost).toBe(
      "https://cdn.npmmirror.com/binaries/playwright",
    );
  } finally {
    await app.close();
    await fs.rm(emptyHome, { recursive: true, force: true });
  }
});

test("setup page can sync skills from the pinned archive", async () => {
  test.skip(
    !home || !process.env.ECOM_E2E_SKILLS,
    "设置 ECOM_E2E_HOME 和 ECOM_E2E_SKILLS=1 后运行技能同步 UI 用例",
  );
  const app = await electron.launch({
    args: [path.resolve(__dirname, "..")],
    env: {
      ...process.env,
      ECOM_DESKTOP_HOME: home,
      ECOM_DESKTOP_DATA: dataRoot,
    },
  });
  const page = await app.firstWindow();
  const sync = page.locator("#sync-skills");
  await expect(sync).toBeEnabled({ timeout: 60_000 });
  await sync.click();
  await expect(page.getByText(/已同步 \d+ 个技能/)).toBeVisible({ timeout: 180_000 });
  await expect(page.getByText("环境已就绪")).toBeVisible({ timeout: 60_000 });
  await app.close();
});

test("packaged app loads the local setup page and starts the sidecar", async () => {
  test.skip(
    !home || !packaged,
    "设置 ECOM_E2E_HOME 和 ECOM_E2E_PACKAGED 后运行打包版用例",
  );
  const app = await electron.launch({
    executablePath: packaged,
    args: [],
    env: {
      ...process.env,
      ECOM_DESKTOP_HOME: home,
      ECOM_DESKTOP_DATA: dataRoot,
    },
  });
  const page = await app.firstWindow();
  await expect(page.getByRole("heading", { name: "运行环境检查" })).toBeVisible();
  const start = page.getByRole("button", { name: "启动工作台" });
  await expect(start).toBeEnabled({ timeout: 60_000 });
  const [workbench] = await Promise.all([
    app.waitForEvent("window", { timeout: 90_000 }),
    start.click(),
  ]);
  await expect(workbench).toHaveURL(/\/workbench/, { timeout: 60_000 });
  await app.close();
});

test("blocks startup when no Python environment is available", async () => {
  const emptyHome = await fs.mkdtemp(path.join(os.tmpdir(), "ecom-desktop-empty-"));
  const emptyBackend = await fs.mkdtemp(path.join(os.tmpdir(), "ecom-backend-empty-"));
  await fs.mkdir(path.join(emptyBackend, "src", "ecom_crawler"), { recursive: true });
  await fs.mkdir(path.join(emptyBackend, "frontend", "dist"), { recursive: true });
  await fs.writeFile(path.join(emptyBackend, "src", "ecom_crawler", "cli.py"), "");
  await fs.writeFile(path.join(emptyBackend, "frontend", "dist", "index.html"), "<html></html>");
  await fs.writeFile(path.join(emptyBackend, "pyproject.toml"), "");
  await fs.writeFile(path.join(emptyBackend, "uv.lock"), "");
  const app = await electron.launch({
    args: [path.resolve(__dirname, "..")],
    env: {
      ...process.env,
      ECOM_DESKTOP_HOME: emptyHome,
      ECOM_DESKTOP_DATA: path.join(emptyHome, "data"),
      ECOM_DESKTOP_CONFIG: path.join(emptyHome, "desktop-config.json"),
      ECOM_DESKTOP_BACKEND: emptyBackend,
      LOCALAPPDATA: emptyHome,
      PATH: path.join(process.env.SystemRoot ?? "C:\\Windows", "System32"),
    },
  });
  try {
    const page = await app.firstWindow();
    await expect(page.getByRole("heading", { name: "运行环境检查" })).toBeVisible();
    await expect(page.getByText(/未找到可用的 Python/)).toBeVisible({ timeout: 60_000 });
    await expect(page.getByText("还有必需项未通过")).toBeVisible({ timeout: 60_000 });
    await expect(page.getByRole("button", { name: "启动工作台" })).toBeDisabled();
  } finally {
    await app.close();
    await fs.rm(emptyHome, { recursive: true, force: true });
    await fs.rm(emptyBackend, { recursive: true, force: true });
  }
});
