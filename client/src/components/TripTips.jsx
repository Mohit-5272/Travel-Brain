import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

/**
 * Normalizes markdown content by fixing common table formatting issues
 * @param {string} markdown - Raw markdown content
 * @returns {string} - Normalized markdown
 */
function normalizeMarkdown(markdown) {
  if (typeof markdown !== 'string') return '';
  
  // Fix collapsed table rows (restore newlines)
  let normalized = markdown.replace(/\|\s*\|/g, '|\n|');
  
  // Ensure table header separator is on its own line
  normalized = normalized.replace(/\|([^\n]+)\|\s*\|[-:\s|]+\|/g, '|$1|\n|---|---|');
  
  // Remove extra whitespace
  normalized = normalized.replace(/\n{3,}/g, '\n\n');
  
  return normalized.trim();
}

/**
 * CalloutBox sub-component for displaying tips with icon and content
 * 
 * @param {Object} props
 * @param {string} props.icon - Emoji or icon to display
 * @param {string} props.title - Title of the callout box
 * @param {string} props.content - Content text to display
 */
function CalloutBox({ icon, title, content }) {
  return (
    <div className="callout-box">
      <div className="callout-icon" aria-hidden="true">{icon}</div>
      <div className="callout-content">
        <h4 className="callout-title">{title}</h4>
        <p className="callout-text">{content}</p>
      </div>
    </div>
  );
}

/**
 * TripTips component
 * 
 * Displays trip tips in callout boxes for packing, insurance, and transport.
 * Falls back to markdown rendering if data format is not recognized.
 * 
 * @param {Object} props
 * @param {TripTipsData|string} props.data - Tips data as JSON object or markdown string
 * 
 * @typedef {Object} TripTipsData
 * @property {string} packing - Packing tips content
 * @property {string} insurance - Insurance tips content
 * @property {string} transport - Transport tips content
 */
export function TripTips({ data }) {
  // Parse JSON data or return null for fallback
  let tipsData = null;
  
  if (typeof data === 'string') {
    try {
      tipsData = JSON.parse(data);
    } catch {
      // Fallback to markdown rendering if JSON parsing fails
      return (
        <div className="md">
          <Markdown remarkPlugins={[remarkGfm]}>
            {normalizeMarkdown(data)}
          </Markdown>
        </div>
      );
    }
  } else if (data && typeof data === 'object') {
    tipsData = data;
  }
  
  // Fallback if data structure is invalid
  if (!tipsData || (!tipsData.packing && !tipsData.insurance && !tipsData.transport)) {
    return (
      <div className="md">
        <Markdown remarkPlugins={[remarkGfm]}>
          {normalizeMarkdown(typeof data === 'string' ? data : JSON.stringify(data))}
        </Markdown>
      </div>
    );
  }
  
  return (
    <div className="trip-tips">
      {tipsData.packing && (
        <CalloutBox
          icon="🎒"
          title="Packing Tips"
          content={tipsData.packing}
        />
      )}
      
      {tipsData.insurance && (
        <CalloutBox
          icon="🛡️"
          title="Insurance Tips"
          content={tipsData.insurance}
        />
      )}
      
      {tipsData.transport && (
        <CalloutBox
          icon="🚗"
          title="Transport Tips"
          content={tipsData.transport}
        />
      )}
    </div>
  );
}
