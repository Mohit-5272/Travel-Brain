import { describe, it, expect } from 'vitest';
import { render } from '@testing-library/react';
import WorldMapBackground from './WorldMapBackground';

describe('WorldMapBackground', () => {
  it('renders an SVG element', () => {
    const { container } = render(<WorldMapBackground />);
    const svg = container.querySelector('svg');
    expect(svg).toBeInTheDocument();
  });

  it('has correct viewBox', () => {
    const { container } = render(<WorldMapBackground />);
    const svg = container.querySelector('svg');
    expect(svg).toHaveAttribute('viewBox', '0 0 1200 600');
  });

  it('includes world-map class', () => {
    const { container } = render(<WorldMapBackground />);
    const svg = container.querySelector('svg');
    expect(svg).toHaveClass('world-map');
  });

  it('accepts custom className', () => {
    const { container } = render(<WorldMapBackground className="custom-class" />);
    const svg = container.querySelector('svg');
    expect(svg).toHaveClass('world-map');
    expect(svg).toHaveClass('custom-class');
  });

  it('has aria-hidden attribute', () => {
    const { container } = render(<WorldMapBackground />);
    const svg = container.querySelector('svg');
    expect(svg).toHaveAttribute('aria-hidden', 'true');
  });

  it('includes dot pattern definition', () => {
    const { container } = render(<WorldMapBackground />);
    const pattern = container.querySelector('pattern#dots');
    expect(pattern).toBeInTheDocument();
  });

  it('includes continent paths', () => {
    const { container } = render(<WorldMapBackground />);
    const paths = container.querySelectorAll('g[opacity="0.15"] path');
    expect(paths.length).toBeGreaterThan(0);
  });

  it('dot pattern uses currentColor', () => {
    const { container } = render(<WorldMapBackground />);
    const circle = container.querySelector('pattern#dots circle');
    expect(circle).toHaveAttribute('fill', 'currentColor');
  });
});
