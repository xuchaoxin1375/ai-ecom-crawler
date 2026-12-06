---
title: 全局命令面板
spec_id: SPEC-118
document_type: spec
status: verified
owner: OpenCode
design: ../118-命令面板设计.md
updated: 2026-12-06
---

# 全局命令面板

## 目标

在已登录应用外壳内提供类似 VS Code Command Palette 的全局命令面板：通过页眉入口、`Ctrl/Cmd+K` 或 `Ctrl/Cmd+Shift+P` 打开，搜索页面和常用动作，并用键盘执行。

## 非目标

- 不做任务、运行记录或构建的实体搜索；不替代各列表页的搜索和筛选。
- 不新增命令历史、最近使用、收藏或自定义快捷键。
- 不改变任务、构建、规则、验证、采集或模型调用。
- 不新增后端接口、数据库字段或依赖。
- 不把命令面板做成移动端专属页面；窄屏使用同一弹层的紧凑布局。

## 任务与边界

| 任务 | 执行者 | 允许修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- |
| T-01 命令数据与面板组件 | OpenCode | `app/frontend/src/app/commands.tsx`、`app/frontend/src/app/CommandPalette.tsx`、对应测试 | 现有 Radix Dialog、lucide-react | 分组、过滤、键盘选择、空状态、combobox/listbox 语义和 axe 用例通过 |
| T-02 外壳入口与快捷键 | OpenCode | `app/frontend/src/app/AppShell.tsx`、`AppShell.test.tsx` | T-01 | 页眉入口和两个快捷键打开；已有模态框时忽略；复制、刷新、退出登录行为正确 |
| T-03 新建类深链 | OpenCode | `app/frontend/src/features/workbench/WorkbenchPage.tsx`、`WorkbenchPage.test.tsx` | T-01 | `?new=task|group|bulk` 打开对应对话框并移除参数；只读实例不打开表单并提示 |
| T-04 文档与验收 | OpenCode | `docs/118-命令面板设计.md`、`docs/specs/SPEC-118.md`、`docs/specs/README.md`、`docs/README.md`、`docs/15-交接.md` | T-01～T-03 | 文档索引、测试结果和 8765 走查一致 |

## 验收条件

| 编号 | 级别 | 条件 |
| --- | --- | --- |
| AC-01 | MUST | 页眉右侧有可发现的命令入口；点击后打开命令面板并聚焦搜索框。 |
| AC-02 | MUST | `Ctrl/Cmd+K` 和 `Ctrl/Cmd+Shift+P` 都能打开面板；页面内拦截默认行为；已有打开的对话框（Radix `data-state="open"` 或 `aria-modal`）时不叠加打开。 |
| AC-03 | MUST | 面板按“页面”“操作”展示命令，覆盖任务工作台、Agent 运行记录、构建记录、模型配置、6 个设置工作区和回收站；命令行纯文本，不逐项配图标。 |
| AC-04 | MUST | 输入标签或关键词可过滤；无匹配显示空状态；每次打开清空上一次查询。 |
| AC-05 | MUST | `↑`／`↓` 循环选择，`Home`／`End` 跳首尾，`Enter` 执行，`Esc` 关闭；输入法组合期间 `Enter` 不执行命令。 |
| AC-06 | MUST | 新建任务、新建目录、批量创建分别导航到 `/workbench?new=task|group|bulk` 并打开对应对话框；参数处理后移除，重复使用仍能再次打开。 |
| AC-07 | MUST | 只读实例不显示新建类命令；直接访问 `?new=*` 时提示只读且不打开表单。 |
| AC-08 | MUST | 复制当前页链接成功或失败都有提示；刷新当前页生效；退出登录仅在配置了访问密钥且本机开发免登录未生效时出现，二次确认后调用现有登出接口并跳转 `/login`。 |
| AC-09 | MUST | 1280、390、320 宽度下无页面级横向溢出；命令列表在弹层内滚动；触控可点击。 |
| AC-10 | MUST | 面板使用 combobox／listbox 语义，关闭后焦点回到页眉入口（执行新建命令时交给新对话框）；新增 axe 用例无违规。 |
| AC-11 | MUST | 不新增后端接口或依赖，不调用模型；前端 lint、typecheck、format:check、build 和全量测试通过；文档链接、示例和导出通过。 |

## 验证

- 前端：90 个测试文件、582 项通过；`npm run lint`、`npm run typecheck`、`npm run format:check`、`npm run build` 通过。新增 CommandPalette 8 项、AppShell 11 项、Workbench 5 项、命令清单 5 项；axe 用例无违规。
- 8765 实际入口：1719×907、1280×900、390×844、320×844 打开页眉入口和两个快捷键；1280／390／320 无页面级横向溢出，320 header 也无溢出；控制台错误 0。
- 8765 实测：输入“构建”过滤后 Enter 跳转 `/builds`；重开后查询清空；空查询显示 0 个命令空状态；遮罩点击关闭；关闭后焦点回到页眉入口。
- 8765 实测：新建任务／目录／批量创建分别打开对应对话框并移除 `?new=`；新建任务对话框打开时 `Ctrl+K` 不叠加面板；新建对话框取得 `#workbench-task-url` 焦点。
- 临时实例 8896（独立 SQLite、访问密钥、`--no-worker`）：命令面板显示 17 条命令和“退出登录”；确认框文案正确，确认后登出并跳转 `/login`；实例已停止。
- 证据在仓库外 `C:\repos\ai-ecom-crawler-evidence\workbench\command-palette-20261205\`，含 notes、1280／390／320 截图、空状态和退出登录确认。
- 文档：`python scripts/check_docs_links.py --require-tracked`、`python scripts/check_examples.py`、`python scripts/export_docs.py` 及 `--check` 复核。

## 风险与回滚

- `Ctrl+K` 在部分浏览器可能先聚焦地址栏，`Ctrl+Shift+P` 可能被浏览器占用；页眉入口是稳定回退，不把浏览器级限制记为页面缺陷。
- 快捷键监听在 `window` 层；如果未来新增全局快捷键，需要统一注册和冲突检查，避免同一组合触发多个动作。
- `?new=` 依赖工作台树加载和只读状态；如果以后工作台路由拆分或弹窗改为全局状态，需要同步调整深链处理。
- 回滚：移除 `<CommandPalette>`、页眉入口、快捷键监听和 `?new=` 处理；不涉及后端、数据库或运行数据迁移。
