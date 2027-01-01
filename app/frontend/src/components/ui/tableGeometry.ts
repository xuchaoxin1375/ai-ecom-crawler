export interface GeometryColumnSpec {
  key: string;
  width: number;
  min: number;
  max: number;
}

export function clampGeometryWidth(
  spec: Pick<GeometryColumnSpec, "min" | "max">,
  value: number,
): number {
  return Math.min(spec.max, Math.max(spec.min, Math.round(value)));
}

export function defaultColumnWidths<K extends string>(
  specs: readonly (GeometryColumnSpec & { key: K })[],
): Record<K, number> {
  return Object.fromEntries(specs.map((spec) => [spec.key, spec.width])) as Record<
    K,
    number
  >;
}

export function sumColumnWidths<K extends string>(
  specs: readonly { key: K }[],
  widths: Record<K, number>,
): number {
  return specs.reduce((total, spec) => total + (widths[spec.key] ?? 0), 0);
}

export function tableMinWidth<K extends string>(
  specs: readonly { key: K }[],
  widths: Record<K, number>,
  fixedWidth: number,
): number {
  return fixedWidth + sumColumnWidths(specs, widths);
}

const TABLE_HEADER_FONT_PX = 14;
const HEADER_HORIZONTAL_INSET = 32;

/** 估算表头文案完整显示所需的列宽（14px 表头 + 左右内边距与把手安全区）。 */
export function headerFitWidth(label: string): number {
  let textWidth = 0;
  for (const char of label) {
    const code = char.codePointAt(0) ?? 0;
    if (code >= 0x2e80) textWidth += TABLE_HEADER_FONT_PX;
    else if ("ilI1.,:;'|!`".includes(char)) textWidth += 4;
    else if ("mwMW@_%".includes(char)) textWidth += 9.5;
    else if (char === " ") textWidth += 4;
    else textWidth += 8.5;
  }
  return Math.ceil(textWidth) + HEADER_HORIZONTAL_INSET;
}
