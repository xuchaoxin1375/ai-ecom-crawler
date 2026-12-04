import { Maximize2, Minimize2 } from "lucide-react";

import { Button } from "../../components/ui/Button";

export function AgentFocusButton({
  focus,
  onToggle,
}: {
  focus: boolean;
  onToggle: () => void;
}) {
  return (
    <Button
      size="sm"
      variant={focus ? "primary" : "ghost"}
      onClick={onToggle}
      aria-label={focus ? "退出专注模式" : "进入专注模式"}
      title={focus ? "退出专注模式（Esc）" : "放大时间线到视口高度；按 Esc 退出"}
    >
      {focus ? (
        <Minimize2 size={13} aria-hidden="true" />
      ) : (
        <Maximize2 size={13} aria-hidden="true" />
      )}
      <span className="sm:hidden">{focus ? "退出" : "专注"}</span>
      <span className="hidden sm:inline">{focus ? "退出专注" : "专注模式"}</span>
    </Button>
  );
}
