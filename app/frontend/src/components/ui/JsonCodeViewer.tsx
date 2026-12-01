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
 * Read-only JSON viewer used by attribute previews. Source rendering,
 * highlighting, copy and line wrapping live in the shared CodeViewer.
 */
export function JsonCodeViewer({
  value,
  fileName = "attributes.json",
  meta,
  ariaLabel = "属性 JSON 代码",
  className,
}: JsonCodeViewerProps) {
  // Pass the compact source; CodeViewer formats it by default and can toggle
  // back to the original one-line JSON.
  const code = useMemo(() => JSON.stringify(value) ?? "", [value]);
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
