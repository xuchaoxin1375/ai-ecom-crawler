## 源码工作区参考稿

这是供项目评审和后续实现对照的 HTML 参考稿。它展示配置 TOML、规则 YAML、属性 JSON 和 Agent 代码片段，以及只读和编辑两种外观。示例内容是合成数据；“应用到草稿”只更新当前页面状态，刷新后恢复，不读写真实配置。

视觉方向已由项目方在 2026-12-01 表示满意；正式组件、读写分流和验收边界见[源码工作区设计参考](../../docs/81-源码工作区设计参考.md)。项目方随后选择生产只读区也使用按需加载的 CodeMirror 6，替换 Prism 逐行高亮；参考稿的两个模式仍用于比较外观和交互，生产实现只接入只读路径，编辑仍未开放。

## 重建与预览

需要 Node.js 和 npm。首次安装依赖需要访问锁文件指定的 npm 包源；构建完成后的页面与编辑器资源从同源加载，不使用 CDN。以下命令在仓库根目录的 PowerShell 执行，生成目录和复制到前端构建目录的文件均不入版本控制。

```powershell
npm --prefix experiments/code-viewer-prototype ci --no-audit --no-fund
npm --prefix experiments/code-viewer-prototype run build
Copy-Item -LiteralPath experiments/code-viewer-prototype/index.html -Destination app/frontend/dist/assets/code-viewer-design-draft.html
Copy-Item -LiteralPath experiments/code-viewer-prototype/dist/code-viewer-source-workbench.js -Destination app/frontend/dist/assets/code-viewer-source-workbench.js
Copy-Item -LiteralPath experiments/code-viewer-prototype/THIRD_PARTY_LICENSES.md -Destination app/frontend/dist/assets/code-viewer-licenses.md
```

需要工作台已有前端构建并通过 `python scripts/serve_dev.py start` 或 `status` 确认 8765 服务可用，然后打开[源码工作区参考稿](http://127.0.0.1:8765/assets/code-viewer-design-draft.html)。如果 `app/frontend/dist/assets` 不存在，先按 [app 环境与测试](../../app/README.md#环境与测试)构建前端。重新构建前端可能清理预览文件，重新执行上述构建和复制步骤即可；只修改 HTML 时重新复制即可。

浏览器需能访问该服务，`file://` 直接打开源码文件不包含生成的编辑器资源。其他操作系统可使用等价的文件复制命令，并保持两个预览文件同目录。

## 来源与范围

`source-workbench.js`、`package.json` 和锁文件由用户提供的参考项目的源码工作台整理而来；本原型仅调整构建输出位置并启用压缩。CodeMirror 和 Lezer 按 MIT 许可使用，Lucide 图标按 ISC 许可使用；各依赖的版权和许可文本见[第三方许可汇总](THIRD_PARTY_LICENSES.md)，参考项目的许可说明见 [NOTICE](NOTICE.md)。这些资产仅供原型演示，生产依赖应使用项目自己的包管理和锁文件重新集成。

2026-12-01 本机用锁文件和 `npm run build` 构建得到 JavaScript 705,066 字节，gzip 9 级 244,957 字节；它包含多个语言和编辑工具，只是参考稿测量值，不是生产首屏或分包体积。生产实现前需按实际版本、语言和加载路径重新测量。

浏览器已走查桌面和 390px 视口，并检查示例编辑、撤销、查找替换、只读切换、场景切换和同源加载。真实设备输入法、读屏、长文件性能、正式主题对比度及保存冲突尚未验收。
