import { useRef } from "react";
import { Ban, Moon, Monitor, Sun, Wind } from "lucide-react";

import { RowActionsMenu } from "../components/ui/DropdownMenu";
import {
  MOTION_EFFECTIVE_LABELS,
  MOTION_MODE_LABELS,
  useMotion,
  type MotionMode,
} from "../lib/motion";
import { THEME_MODE_LABELS, useTheme, type ThemeMode } from "../lib/theme";

const THEME_ICONS: Record<ThemeMode, typeof Monitor> = {
  system: Monitor,
  dark: Moon,
  light: Sun,
};

const THEME_ORDER: ThemeMode[] = ["system", "dark", "light"];

const MOTION_ICONS: Record<MotionMode, typeof Monitor> = {
  system: Monitor,
  reduced: Wind,
  off: Ban,
};

const MOTION_ORDER: MotionMode[] = ["system", "reduced", "off"];

/**
 * 页眉主题与动效入口：触发器显示当前主题图标；动效生效为减弱／关闭时
 * 在按钮角标叠加状态图标（可访问名称同步说明）。菜单内分两组点选三态，
 * 主题切换带涟漪扩散（动效减弱／关闭时瞬时切换）。
 */
export function ThemeMenu() {
  const { mode, setMode } = useTheme();
  const {
    mode: motionMode,
    effective: motionEffective,
    setMode: setMotionMode,
  } = useMotion();
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const Icon = THEME_ICONS[mode];
  const MotionBadgeIcon =
    motionEffective === "reduced" ? Wind : motionEffective === "off" ? Ban : null;
  const triggerLabel = `主题：${THEME_MODE_LABELS[mode]}；${MOTION_EFFECTIVE_LABELS[motionEffective]}`;

  function rippleOrigin() {
    const rect = triggerRef.current?.getBoundingClientRect();
    if (!rect) return undefined;
    return { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 };
  }

  return (
    <RowActionsMenu
      label={triggerLabel}
      align="end"
      groups={[
        THEME_ORDER.map((candidate) => {
          const CandidateIcon = THEME_ICONS[candidate];
          return {
            key: `theme-${candidate}`,
            label: THEME_MODE_LABELS[candidate],
            icon: <CandidateIcon size={14} aria-hidden="true" />,
            hint: candidate === mode ? "当前" : undefined,
            onSelect: () => setMode(candidate, rippleOrigin()),
          };
        }),
        MOTION_ORDER.map((candidate) => {
          const CandidateIcon = MOTION_ICONS[candidate];
          return {
            key: `motion-${candidate}`,
            label: MOTION_MODE_LABELS[candidate],
            icon: <CandidateIcon size={14} aria-hidden="true" />,
            hint: candidate === motionMode ? "当前" : undefined,
            onSelect: () => setMotionMode(candidate),
          };
        }),
      ]}
      trigger={
        <button
          ref={triggerRef}
          type="button"
          data-header-theme=""
          className="relative flex h-9 w-9 shrink-0 items-center justify-center rounded-control text-ink-2 transition-colors hover:bg-surface-muted hover:text-ink data-[state=open]:bg-surface-muted data-[state=open]:text-ink"
          aria-label={triggerLabel}
          title={`${triggerLabel}（菜单内切换）`}
        >
          <Icon size={16} aria-hidden="true" />
          {MotionBadgeIcon ? (
            <span
              data-motion-badge={motionEffective}
              aria-hidden="true"
              className="absolute -top-1 -right-1 flex h-3.5 w-3.5 items-center justify-center rounded-full bg-warning text-ink ring-2 ring-surface"
            >
              <MotionBadgeIcon size={9} strokeWidth={2.5} />
            </span>
          ) : null}
        </button>
      }
    />
  );
}
