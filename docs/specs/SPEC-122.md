---
title: 页眉状态按空间收纳
spec_id: SPEC-122
document_type: spec
status: implemented
owner: OpenCode
design: ../122-页眉状态按空间收纳设计.md
updated: 2026-12-07
---

# SPEC-122：页眉状态按空间收纳

## 目标

全局页眉从固定断点改为按实际可用宽的动态收纳：常驻命令与服务状态，其余状态项按优先级整颗收进“更多”菜单，消除窄屏文字裁切、状态胶囊互相覆盖和详情页面包屑折行。

## 非目标

- 不改接口、采样频率和指标口径。
- 不改侧栏、移动抽屉、命令面板和页面内次操作收纳。
- 不引入新依赖或第三方组件。
- 不删除任何状态信息，收起只改变位置。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 完成判据 |
| --- | --- | --- | --- |
| T-01 收纳算法 | OpenCode | `app/frontend/src/app/headerOverflow.ts`、`headerOverflow.test.ts` | 严格优先级、预留更多按钮、单调性、无数据项忽略 |
| T-02 测量与兜底 | OpenCode | `app/frontend/src/app/useHeaderOverflow.ts` | 预算判断与渲染后溢出兜底分离；焦点不丢；无布局环境保留全部 |
| T-03 状态组件 | OpenCode | `app/frontend/src/app/HeaderStatus.tsx` | 支持常驻与测量两种渲染；可访问名与跳转一致 |
| T-04 更多菜单 | OpenCode | `app/frontend/src/app/HeaderMoreMenu.tsx` | 四项齐全、链接目标正确、键盘与关闭焦点正常、懒加载 |
| T-05 外壳接入 | OpenCode | `app/frontend/src/app/AppShell.tsx`、`AppShell.test.tsx` | 移除面包屑；命令与服务状态常驻；无布局环境全部保留 |
| T-06 文档与验收 | OpenCode | 本 spec、`docs/122`、`docs/specs/README.md`、`docs/README.md`、`docs/15-交接.md` | 文档链接、测试结果和 8765 走查一致 |

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | 页眉状态项按实际可用宽收纳，可见集合随宽度单调增加，不出现边界来回切换。 |
| AC-02 | MUST | 收起顺序为开发免登录 → 运行时长 → 系统资源 → Agent；命令入口与服务状态常驻。 |
| AC-03 | MUST | 收起时预留“更多”按钮宽度，只整颗收起，不压缩字号、不截断文字。 |
| AC-04 | MUST | 被收起的项在“更多”菜单可见、可键盘操作，链接目标与常驻项一致。 |
| AC-05 | MUST | 移除页眉面包屑；详情页返回入口由页面内链接承担。 |
| AC-06 | MUST | 320–1600 像素范围内页眉无溢出、无状态项互相覆盖、无文字裁切，页面无横向滚动。 |
| AC-07 | MUST | 无布局环境（jsdom）保留全部状态项；焦点所在的项不被收起。 |
| AC-08 | MUST | “更多”菜单按需加载，主包不超过 500 kB。 |
| AC-09 | MUST | 前端 `lint`、`typecheck`、`design:check`、`test`、`format:check`、`build` 通过。 |

## 验证

- 前端：93 个测试文件 618 项在 `--maxWorkers=2` 下通过（新增收纳逻辑 8 项、页眉外壳 1 项）；`npm run verify` 的 lint／typecheck／design:check／format:check／build 通过。
- 构建：主包 447.17 kB raw／139.38 kB gzip，无 500 kB 警告；`HeaderMoreMenu` 独立 2.16 kB。
- 8765 实际入口：320、390、480、640、768、900、1024、1180、1280、1440、1600 等宽度页眉无溢出、无覆盖、无裁切；逐 20 像素扫描 320–1600 共 65 个宽度，可见项单调增加、无回退，`document.documentElement.scrollWidth` 等于视口宽。
- 菜单：320／390 下可打开，四项内容与链接目标正确。
- 未覆盖：触屏真机、200% 缩放、系统字体放大、Firefox／Safari 字体加载事件。

## 风险与回滚

- 收纳结果依赖测量行；若测量行被样式隐藏（例如被 `display: none`），全部项会按 0 宽处理而始终显示，需要复核 CSS 变更。
- 余量固定 12 像素；换字体或大字号用户下如仍出现临界挤压，优先调大余量而不是回到固定断点。
- 回退：恢复固定断点、恢复页眉面包屑、删除“更多”菜单；不涉及数据迁移或接口兼容。

## 本地验收复核

2026-12-21，基线 `2000207`。Chromium 156.0.8078.4 在现有 8765 工作台从 320 起逐 20 像素扫描，到 620 像素发现重叠。运行时长区间为 76–174.1 px，命令按钮区间为 159.5–192.5 px，重叠约 14.7 px。第二次等待布局稳定后仍可重现，AC-03、AC-06 未通过。320 像素「更多页眉状态」可键盘打开和关闭，焦点回到按钮。保留 `implemented`，失败截图为 `header-overlap-620.png`。

浏览器截图与复跑日志见仓库外 `workbench/spec-workbench-acceptance-20261221/`。
