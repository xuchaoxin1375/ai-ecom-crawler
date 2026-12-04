import type { BuildVisualItem } from "../../lib/api";

export function visualKindLabel(kind: BuildVisualItem["kind"]): string {
  if (kind === "screenshot") return "商品页截图";
  if (kind === "product_image") return "商品图";
  return "图片";
}
