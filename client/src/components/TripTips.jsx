import { tryParseJSON } from '../utils/json.js';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { normalizeMarkdown } from '../utils/markdown.js';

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
  const tipsData = tryParseJSON(data);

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
