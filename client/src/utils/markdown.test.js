import { describe, it, expect } from 'vitest';
import { normalizeMarkdown } from './markdown.js';

describe('normalizeMarkdown', () => {
  describe('collapsed table rows', () => {
    it('should fix collapsed table rows by restoring newlines', () => {
      const malformed = '| Header 1 | Header 2 || Row 1 | Data 1 |';
      const result = normalizeMarkdown(malformed);
      
      expect(result).toContain('|\n|');
      expect(result.split('\n').length).toBeGreaterThan(1);
    });

    it('should handle multiple collapsed rows', () => {
      const malformed = '| A | B || C | D || E | F |';
      const result = normalizeMarkdown(malformed);
      
      const lines = result.split('\n');
      expect(lines.length).toBeGreaterThan(2);
    });

    it('should handle collapsed rows with whitespace variations', () => {
      const malformed = '| Header |  | Row |';
      const result = normalizeMarkdown(malformed);
      
      expect(result).toContain('|\n|');
    });
  });

  describe('table header separator', () => {
    it('should ensure header separator is on its own line', () => {
      const malformed = '| Name | Age ||---|---|';
      const result = normalizeMarkdown(malformed);
      
      const lines = result.split('\n');
      expect(lines.some(line => line.includes('---|---'))).toBe(true);
    });

    it('should handle separator immediately after header', () => {
      const malformed = '| Col1 | Col2 ||---|---|';
      const result = normalizeMarkdown(malformed);
      
      expect(result).toMatch(/\|\n\|---\|---\|/);
    });

    it('should preserve properly formatted separator', () => {
      const wellFormed = '| Header |\n|---|\n| Data |';
      const result = normalizeMarkdown(wellFormed);
      
      expect(result).toContain('|---|');
    });
  });

  describe('excessive whitespace', () => {
    it('should reduce triple newlines to double', () => {
      const malformed = 'Line 1\n\n\nLine 2';
      const result = normalizeMarkdown(malformed);
      
      expect(result).toBe('Line 1\n\nLine 2');
    });

    it('should reduce quadruple newlines to double', () => {
      const malformed = 'Section 1\n\n\n\nSection 2';
      const result = normalizeMarkdown(malformed);
      
      expect(result).toBe('Section 1\n\nSection 2');
    });

    it('should handle multiple excessive whitespace sections', () => {
      const malformed = 'A\n\n\nB\n\n\n\nC\n\n\nD';
      const result = normalizeMarkdown(malformed);
      
      expect(result).not.toContain('\n\n\n');
      expect(result).toBe('A\n\nB\n\nC\n\nD');
    });

    it('should preserve double newlines', () => {
      const wellFormed = 'Paragraph 1\n\nParagraph 2';
      const result = normalizeMarkdown(wellFormed);
      
      expect(result).toBe('Paragraph 1\n\nParagraph 2');
    });
  });

  describe('non-string inputs', () => {
    it('should handle null input', () => {
      const result = normalizeMarkdown(null);
      expect(result).toBe('');
    });

    it('should handle undefined input', () => {
      const result = normalizeMarkdown(undefined);
      expect(result).toBe('');
    });

    it('should handle number input', () => {
      const result = normalizeMarkdown(123);
      expect(result).toBe('');
    });

    it('should handle boolean input', () => {
      const result = normalizeMarkdown(true);
      expect(result).toBe('');
    });

    it('should handle object input', () => {
      const result = normalizeMarkdown({ key: 'value' });
      expect(result).toBe('');
    });

    it('should handle array input', () => {
      const result = normalizeMarkdown(['item1', 'item2']);
      expect(result).toBe('');
    });
  });

  describe('edge cases', () => {
    it('should handle empty string', () => {
      const result = normalizeMarkdown('');
      expect(result).toBe('');
    });

    it('should handle whitespace-only string', () => {
      const result = normalizeMarkdown('   \n  \n  ');
      expect(result).toBe('');
    });

    it('should trim leading and trailing whitespace', () => {
      const malformed = '  \n\n  Some content  \n\n  ';
      const result = normalizeMarkdown(malformed);
      
      expect(result).not.toMatch(/^\s+/);
      expect(result).not.toMatch(/\s+$/);
    });

    it('should handle already normalized markdown', () => {
      const wellFormed = '| Header |\n|---|\n| Data |\n\nParagraph text';
      const result = normalizeMarkdown(wellFormed);
      
      // Should remain largely unchanged
      expect(result).toContain('| Header |');
      expect(result).toContain('| Data |');
      expect(result).toContain('Paragraph text');
    });

    it('should handle single line without modification needs', () => {
      const simple = 'Just a simple line of text';
      const result = normalizeMarkdown(simple);
      
      expect(result).toBe('Just a simple line of text');
    });
  });

  describe('real-world malformed table examples', () => {
    it('should handle complete malformed table with header', () => {
      const malformed = '| Destination | Price || London | $500 || Paris | $600 |';
      const result = normalizeMarkdown(malformed);
      
      const lines = result.split('\n');
      expect(lines.length).toBeGreaterThanOrEqual(2);
      expect(result).toContain('Destination');
      expect(result).toContain('London');
      expect(result).toContain('Paris');
    });

    it('should handle table with header and separator collapsed', () => {
      const malformed = '| City | Country ||---|---|| NYC | USA || Tokyo | Japan |';
      const result = normalizeMarkdown(malformed);
      
      expect(result).toMatch(/\|---\|---\|/);
      const lines = result.split('\n');
      expect(lines.length).toBeGreaterThanOrEqual(3);
    });

    it('should handle multi-column table with data', () => {
      const malformed = '| Flight | Departure | Arrival || AA123 | 9:00 AM | 12:00 PM || BA456 | 2:00 PM | 5:00 PM |';
      const result = normalizeMarkdown(malformed);
      
      expect(result).toContain('Flight');
      expect(result).toContain('AA123');
      expect(result).toContain('BA456');
      const lines = result.split('\n');
      expect(lines.length).toBeGreaterThanOrEqual(2);
    });

    it('should handle table embedded in markdown with excessive whitespace', () => {
      const malformed = '# Travel Options\n\n\n| Option | Cost || Budget | $200 || Premium | $500 |\n\n\n\nEnd of list';
      const result = normalizeMarkdown(malformed);
      
      expect(result).toContain('# Travel Options');
      expect(result).toContain('Budget');
      expect(result).toContain('Premium');
      expect(result).not.toContain('\n\n\n');
      expect(result).toContain('\n\n');
    });

    it('should handle complex mixed content', () => {
      const malformed = `
## Itinerary


| Day | Activity || 1 | Sightseeing || 2 | Beach |


Final notes
      `.trim();
      
      const result = normalizeMarkdown(malformed);
      
      expect(result).toContain('## Itinerary');
      expect(result).toContain('Day');
      expect(result).toContain('Sightseeing');
      expect(result).toContain('Beach');
      expect(result).toContain('Final notes');
      expect(result).not.toContain('\n\n\n');
    });

    it('should handle table with empty cells', () => {
      const malformed = '| Name | Value || Item1 |  || Item2 | Data |';
      const result = normalizeMarkdown(malformed);
      
      const lines = result.split('\n');
      expect(lines.length).toBeGreaterThanOrEqual(2);
      expect(result).toContain('Item1');
      expect(result).toContain('Item2');
    });

    it('should handle single row table (no data rows)', () => {
      const malformed = '| Header 1 | Header 2 | Header 3 |';
      const result = normalizeMarkdown(malformed);
      
      expect(result).toContain('Header 1');
      expect(result).toContain('Header 2');
      expect(result).toContain('Header 3');
    });
  });

  describe('combined malformations', () => {
    it('should handle collapsed rows AND excessive whitespace', () => {
      const malformed = '| A | B |\n\n\n\n| C | D || E | F |';
      const result = normalizeMarkdown(malformed);
      
      expect(result).not.toContain('\n\n\n');
      const lines = result.split('\n').filter(l => l.trim());
      expect(lines.length).toBeGreaterThanOrEqual(2);
    });

    it('should handle all malformations together', () => {
      const malformed = '| H1 | H2 ||---|---|| Data1 | Data2 |\n\n\n\nMore content';
      const result = normalizeMarkdown(malformed);
      
      expect(result).toMatch(/\|---\|---\|/);
      expect(result).not.toContain('\n\n\n');
      expect(result).toContain('More content');
      const lines = result.split('\n');
      expect(lines.length).toBeGreaterThanOrEqual(3);
    });
  });
});
