import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";

import { _electron as electron, expect, test } from "@playwright/test";

const home = process.env.ECOM_E2E_HOME;
const packaged = process.env.ECOM_E2E_PACKAGED;
const dataRoot = home ? path.join(home, "data") : "";

test.skip(!home, "设置 ECOM_E2E_HOME 指向已安装运行环境的托管目录后运行");

test("setup page checks the environment and opens the workbench", async () => {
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

test.skip(!process.env.ECOM_E2E_SKILLS, "设置 ECOM_E2E_SKILLS=1 运行技能同步 UI 用例");
test("setup page can sync skills from the pinned archive", async () => {
  const app = await electron.launch({
    args: [path.resolve(__dirname, "..")],
    env: {
      ...process.env,
      ECOM_DESKTOP_HOME: home,
      ECOM_DESKTOP_DATA: dataRoot,
    },
  });
  const page = await app.firstWindow();
  const sync = page.getByRole("button", { name: "同步技能" });
  await expect(sync).toBeEnabled({ timeout: 60_000 });
  await sync.click();
  await expect(page.getByText(/已同步 \d+ 个技能/)).toBeVisible({ timeout: 180_000 });
  await expect(page.getByText("环境已就绪")).toBeVisible({ timeout: 60_000 });
  await app.close();
});

test.skip(!packaged, "设置 ECOM_E2E_PACKAGED 指向已打包的 exe 后运行");
test("packaged app loads the local setup page and starts the sidecar", async () => {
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

test("blocks startup when the managed runtime is missing", async () => {
  const emptyHome = await fs.mkdtemp(path.join(os.tmpdir(), "ecom-desktop-empty-"));
  const app = await electron.launch({
    args: [path.resolve(__dirname, "..")],
    env: {
      ...process.env,
      ECOM_DESKTOP_HOME: emptyHome,
      ECOM_DESKTOP_DATA: path.join(emptyHome, "data"),
    },
  });
  try {
    const page = await app.firstWindow();
    await expect(page.getByRole("heading", { name: "运行环境检查" })).toBeVisible();
    await expect(page.getByText("还有必需项未通过")).toBeVisible({ timeout: 60_000 });
    await expect(page.getByRole("button", { name: "启动工作台" })).toBeDisabled();
  } finally {
    await app.close();
    await fs.rm(emptyHome, { recursive: true, force: true });
  }
});
