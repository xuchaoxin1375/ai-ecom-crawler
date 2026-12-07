import { cn } from "../../lib/cn";

type AppMarkProps = {
  className?: string;
};

/** 蜘蛛品牌标识：favicon 与页眉品牌块共用同一线描素材；Electron 桌面图标使用完整蜘蛛／蛛网。 */
export function AppMark({ className }: AppMarkProps) {
  // 与 index.html 的 favicon 版本保持一致；图标变化时递增，绕开浏览器图标缓存。
  return (
    <img
      src="/favicon.svg?v=4"
      alt=""
      width={28}
      height={28}
      draggable={false}
      className={cn("h-7 w-7 shrink-0 select-none", className)}
    />
  );
}
