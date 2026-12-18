// Result sections accept structured data or serialized JSON. Plain text falls back to markdown.
export function tryParseJSON(value, fallback = null) {
  if (typeof value !== "string") return typeof value === "object" ? value : null;
  try {
    return JSON.parse(value);
  } catch {
    return fallback;
  }
}
