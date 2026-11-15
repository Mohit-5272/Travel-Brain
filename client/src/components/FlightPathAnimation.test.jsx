import { describe, it, expect } from 'vitest';
import { render } from '@testing-library/react';
import FlightPathAnimation from './FlightPathAnimation';

describe('FlightPathAnimation', () => {
  it('renders an SVG element', () => {
    const { container } = render(<FlightPathAnimation />);
    const svg = container.querySelector('svg');
    expect(svg).toBeTruthy();
  });

  it('has correct viewBox', () => {
    const { container } = render(<FlightPathAnimation />);
    const svg = container.querySelector('svg');
    expect(svg.getAttribute('viewBox')).toBe('0 0 1200 600');
  });

  it('includes flight-path class', () => {
    const { container } = render(<FlightPathAnimation />);
    const svg = container.querySelector('svg');
    expect(svg.classList.contains('flight-path')).toBe(true);
  });

  it('has aria-hidden attribute', () => {
    const { container } = render(<FlightPathAnimation />);
    const svg = container.querySelector('svg');
    expect(svg.getAttribute('aria-hidden')).toBe('true');
  });

  it('includes a curved path with quadratic bezier', () => {
    const { container } = render(<FlightPathAnimation />);
    const path = container.querySelector('path');
    expect(path).toBeTruthy();
    expect(path.getAttribute('d')).toBe('M200,300 Q600,150 1000,300');
  });

  it('path uses --primary color', () => {
    const { container } = render(<FlightPathAnimation />);
    const path = container.querySelector('path');
    expect(path.getAttribute('stroke')).toBe('var(--primary)');
  });

  it('includes marker circle at path end', () => {
    const { container } = render(<FlightPathAnimation />);
    const circle = container.querySelector('circle.flight-path-marker');
    expect(circle).toBeTruthy();
    expect(circle.getAttribute('cx')).toBe('1000');
    expect(circle.getAttribute('cy')).toBe('300');
    expect(circle.getAttribute('r')).toBe('4');
    expect(circle.getAttribute('fill')).toBe('var(--primary)');
  });

  it('path has flight-path-line class by default', () => {
    const { container } = render(<FlightPathAnimation />);
    const path = container.querySelector('path');
    expect(path.classList.contains('flight-path-line')).toBe(true);
  });

  it('sets strokeDasharray for animation', () => {
    const { container } = render(<FlightPathAnimation />);
    const path = container.querySelector('path');
    expect(path.getAttribute('stroke-dasharray')).toBe('800');
  });

  it('sets strokeDashoffset for animation', () => {
    const { container } = render(<FlightPathAnimation />);
    const path = container.querySelector('path');
    expect(path.getAttribute('stroke-dashoffset')).toBe('800');
  });

  describe('with reduced motion', () => {
    it('adds no-animation class when reduced is true', () => {
      const { container } = render(<FlightPathAnimation reduced={true} />);
      const path = container.querySelector('path');
      expect(path.classList.contains('no-animation')).toBe(true);
    });

    it('sets strokeDasharray to dashed pattern when reduced is true', () => {
      const { container } = render(<FlightPathAnimation reduced={true} />);
      const path = container.querySelector('path');
      expect(path.getAttribute('stroke-dasharray')).toBe('8 4');
    });

    it('sets strokeDashoffset to 0 when reduced is true', () => {
      const { container } = render(<FlightPathAnimation reduced={true} />);
      const path = container.querySelector('path');
      expect(path.getAttribute('stroke-dashoffset')).toBe('0');
    });
  });

  it('uses thin stroke width', () => {
    const { container } = render(<FlightPathAnimation />);
    const path = container.querySelector('path');
    expect(path.getAttribute('stroke-width')).toBe('2');
  });

  it('has round line caps', () => {
    const { container } = render(<FlightPathAnimation />);
    const path = container.querySelector('path');
    expect(path.getAttribute('stroke-linecap')).toBe('round');
  });

  it('path has no fill', () => {
    const { container } = render(<FlightPathAnimation />);
    const path = container.querySelector('path');
    expect(path.getAttribute('fill')).toBe('none');
  });
});
