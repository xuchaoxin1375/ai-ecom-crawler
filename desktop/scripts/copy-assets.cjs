const fs = require("node:fs");
const path = require("node:path");

const root = path.resolve(__dirname, "..");
const source = path.join(root, "src", "setup");
const target = path.join(root, "dist", "setup");

fs.mkdirSync(target, { recursive: true });
for (const name of ["index.html", "styles.css"]) {
  fs.copyFileSync(path.join(source, name), path.join(target, name));
}
