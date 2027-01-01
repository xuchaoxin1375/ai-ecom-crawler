export interface ContextMenuPositionInput {
  x: number;
  y: number;
  width: number;
  height: number;
  viewportWidth: number;
  viewportHeight: number;
  padding?: number;
}

export interface ContextMenuPosition {
  left: number;
  top: number;
}

/**
 * 计算固定定位菜单的视口内坐标：优先保持指针在菜单左上角；右侧或下方空间不足时
 * 向指针左侧/上方翻转，最后夹取到视口安全边距内。
 */
export function positionContextMenu({
  x,
  y,
  width,
  height,
  viewportWidth,
  viewportHeight,
  padding = 10,
}: ContextMenuPositionInput): ContextMenuPosition {
  const maxLeft = Math.max(padding, viewportWidth - width - padding);
  const maxTop = Math.max(padding, viewportHeight - height - padding);
  const preferredLeft = x + width > viewportWidth - padding ? x - width : x;
  const preferredTop = y + height > viewportHeight - padding ? y - height : y;
  return {
    left: Math.round(Math.min(Math.max(padding, preferredLeft), maxLeft)),
    top: Math.round(Math.min(Math.max(padding, preferredTop), maxTop)),
  };
}
