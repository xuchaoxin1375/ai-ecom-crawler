import { useMemo } from "react";
import { CodeViewer } from "./CodeViewer";

interface JsonCodeViewerProps {
  value: unknown;
  fileName?: string;
  meta?: string;
  ariaLabel?: string;
  className?: string;
}

/**
 * Read-only JSON viewer used by attribute previews. The source rendering,
 * Prism highlighting, copy and line wrapping live in the shared CodeViewer.
 */
export function JsonCodeViewer({
  value,
  fileName = "attributes.json",
  meta,
  ariaLabel = "属性 JSON 代码",
  className,
}: JsonCodeViewerProps) {
  const code = useMemo(() => JSON.stringify(value, null, 2) ?? "", [value]);
  return (
    <CodeViewer
      code={code}
      language="json"
      fileName={fileName}
      meta={meta}
      ariaLabel={ariaLabel}
      className={className}
    />
  );
}
