const fs = require("node:fs");
const path = require("node:path");
const { spawnSync } = require("node:child_process");

const electronDir = path.dirname(require.resolve("electron/package.json"));
const pathFile = path.join(electronDir, "path.txt");
const binaryName = fs.existsSync(pathFile) ? fs.readFileSync(pathFile, "utf8").trim() : "";
const binary = binaryName ? path.join(electronDir, "dist", binaryName) : "";
if (binary && fs.existsSync(binary)) process.exit(0);

const result = spawnSync(process.execPath, [path.join(electronDir, "install.js")], {
  stdio: "inherit",
  env: process.env,
});
process.exit(result.status ?? 1);
