import { Link } from "react-router-dom";

export function NotFoundPage() {
  return (
    <div className="rounded-panel border border-line bg-surface px-6 py-12">
      <p className="text-sm font-semibold text-ink">页面不存在</p>
      <p className="mt-1 text-sm text-ink-3">
        当前版本覆盖任务工作台、Agent 运行记录和构建详情。请从任务工作台继续操作。
      </p>
      <Link
        className="mt-4 inline-flex h-9 items-center rounded-control bg-accent px-4 text-sm font-medium text-white hover:bg-accent-hover"
        to="/workbench"
      >
        返回任务工作台
      </Link>
    </div>
  );
}
