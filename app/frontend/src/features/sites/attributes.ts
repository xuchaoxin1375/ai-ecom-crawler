export interface AttributeGroup {
  name: string;
  values: string[];
}

function splitEscaped(value: string, separator: string): string[] {
  const parts: string[] = [];
  let buffer = "";
  for (let index = 0; index < value.length; index += 1) {
    const character = value[index];
    if (character === "\\" && index + 1 < value.length) {
      buffer += character + value[index + 1];
      index += 1;
      continue;
    }
    if (character === separator) {
      parts.push(buffer);
      buffer = "";
      continue;
    }
    buffer += character;
  }
  parts.push(buffer);
  return parts;
}

function unescapeAttribute(value: string): string {
  let result = "";
  for (let index = 0; index < value.length; index += 1) {
    if (value[index] === "\\" && index + 1 < value.length) {
      result += value[index + 1];
      index += 1;
      continue;
    }
    result += value[index];
  }
  return result;
}

/**
 * Parse the documented compatibility string (`Size#S|M~Color#Red|Blue`) into
 * the same group shape the backend uses for `options` (`bridge.parse_attributes`
 * in `app/src/ecom_crawler/bridge.py`). Escaped `\\`, `#`, `|` and `~` stay
 * inside the value instead of acting as separators; keep the two parsers in
 * sync when the docs/02 format changes.
 */
export function parseAttributeGroups(value: string): AttributeGroup[] {
  if (!value.trim()) return [];
  const groups: AttributeGroup[] = [];
  for (const rawGroup of splitEscaped(value, "~")) {
    if (!rawGroup) continue;
    const parts = splitEscaped(rawGroup, "#");
    if (parts.length !== 2) continue;
    const name = unescapeAttribute(parts[0]).trim();
    const values = splitEscaped(parts[1], "|")
      .map((item) => unescapeAttribute(item).trim())
      .filter(Boolean);
    if (name && values.length) groups.push({ name, values });
  }
  return groups;
}

export function attributeValueCount(groups: AttributeGroup[]): number {
  return groups.reduce((total, group) => total + group.values.length, 0);
}
