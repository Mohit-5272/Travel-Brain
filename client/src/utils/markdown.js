/**
 * Normalizes malformed markdown, particularly fixing collapsed table rows
 * @param {string} markdown - Raw markdown string
 * @returns {string} - Normalized markdown
 */
export function normalizeMarkdown(markdown) {
  if (typeof markdown !== 'string') return '';
  
  // Fix collapsed table rows (restore newlines)
  let normalized = markdown.replace(/\|\s*\|/g, '|\n|');
  
  // Ensure table header separator is on its own line
  normalized = normalized.replace(/\|([^\n]+)\|\s*\|[-:\s|]+\|/g, '|$1|\n|---|---|');
  
  // Remove extra whitespace
  normalized = normalized.replace(/\n{3,}/g, '\n\n');
  
  return normalized.trim();
}
