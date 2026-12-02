# Third-Party Notices

本仓库包含以下第三方源代码的修改副本，按原许可使用。第三方依赖的许可信息仍以各自包内的 `LICENSE` 为准。

## Streamdown 与 CJK 插件

- 来源：<https://github.com/vercel/streamdown>
- 使用方式：作为 `app/frontend` 的 npm 运行时依赖，不复制源码；通过 `AgentMarkdown` 包装调用。
- 版本：`streamdown` 2.5.x、`@streamdown/cjk` 1.0.x
- 许可：Apache-2.0
- 说明：用于 Agent 输出的流式 Markdown、GFM 表格、代码块控制和 CJK 换行；未启用 `@streamdown/code` 的 Shiki 语法高亮。

## shadcn/ui Trace

- 来源：<https://ui.shadcn.com/docs/components/base/trace>
- Registry 源：<https://ui.shadcn.com/r/styles/base-rhea/trace.json>
- 本仓库文件：`app/frontend/src/components/ui/trace.tsx`
- 许可：MIT
- 版权：Copyright (c) 2023 shadcn
- 修改说明：按项目 Tailwind 令牌、`lucide-react` 图标和 Radix `Collapsible` 做了适配，替换了 shadcn 文档站的占位组件。

```text
MIT License

Copyright (c) 2023 shadcn

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
