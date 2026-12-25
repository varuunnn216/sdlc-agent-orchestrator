import { useEffect, useRef } from 'react';
import { ROLES, ROLE_COLOUR, type RoleId } from './roles';

/**
 * A cloud of points that takes the shape of whichever role holds the ticket: a checklist for
 * the planner, a code tag for the coder, a flask for the tester, an eye for the reviewer and a
 * pull request for the person. Around it turns a ring with one arc per role, the active one lit.
 * Plain canvas. It pauses off screen, and draws a still frame when reduced motion is preferred.
 */

const GLYPH_POINTS = 1500;
const RING_POINTS = 500;
const TAU = Math.PI * 2;
const GRID = 160;

/** Deterministic noise in [0, 1), so every visit draws the same cloud. */
function hash(i: number): number {
  const s = Math.sin(i * 12.9898 + 78.233) * 43758.5453;
  return s - Math.floor(s);
}

type Draw = (c: CanvasRenderingContext2D) => void;

/** Each glyph is drawn once on a 100 by 100 grid, then sampled into points. */
const GLYPHS: Record<RoleId, Draw> = {
  planner: (c) => {
    [22, 50, 78].forEach((y, row) => {
      c.beginPath();
      if (row < 2) {
        c.moveTo(8, y);
        c.lineTo(15, y + 7);
        c.lineTo(28, y - 8);
      } else {
        c.rect(10, y - 7, 15, 15);
      }
      c.stroke();
      c.beginPath();
      c.moveTo(43, y);
      c.lineTo(row === 1 ? 78 : 92, y);
      c.stroke();
    });
  },
  coder: (c) => {
    c.beginPath();
    c.moveTo(28, 24);
    c.lineTo(5, 50);
    c.lineTo(28, 76);
    c.moveTo(72, 24);
    c.lineTo(95, 50);
    c.lineTo(72, 76);
    c.moveTo(59, 14);
    c.lineTo(41, 86);
    c.stroke();
  },
  tester: (c) => {
    c.beginPath();
    c.moveTo(34, 8);
    c.lineTo(66, 8);
    c.moveTo(41, 8);
    c.lineTo(41, 38);
    c.lineTo(15, 84);
    c.quadraticCurveTo(12, 93, 22, 93);
    c.lineTo(78, 93);
    c.quadraticCurveTo(88, 93, 85, 84);
    c.lineTo(59, 38);
    c.lineTo(59, 8);
    c.stroke();
    c.beginPath();
    c.moveTo(29, 68);
    c.lineTo(71, 68);
    c.lineTo(81, 88);
    c.lineTo(19, 88);
    c.fill();
  },
  reviewer: (c) => {
    c.beginPath();
    c.moveTo(3, 50);
    c.quadraticCurveTo(50, -6, 97, 50);
    c.quadraticCurveTo(50, 106, 3, 50);
    c.stroke();
    c.beginPath();
    c.arc(50, 50, 14, 0, TAU);
    c.fill();
  },
  you: (c) => {
    [
      [24, 18],
      [24, 82],
      [76, 82],
    ].forEach(([x, y]) => {
      c.beginPath();
      c.arc(x, y, 10, 0, TAU);
      c.stroke();
    });
    c.beginPath();
    c.moveTo(24, 28);
    c.lineTo(24, 72);
    c.moveTo(76, 72);
    c.lineTo(76, 36);
    c.quadraticCurveTo(76, 18, 58, 18);
    c.lineTo(46, 18);
    c.moveTo(58, 5);
    c.lineTo(45, 18);
    c.lineTo(58, 31);
    c.stroke();
  },
};

function sample(draw: Draw): Float32Array {
  const out = new Float32Array(GLYPH_POINTS * 3);
  const canvas = document.createElement('canvas');
  canvas.width = GRID;
  canvas.height = GRID;
  const c = canvas.getContext('2d', { willReadFrequently: true });
  if (!c) return out;
  c.scale(GRID / 100, GRID / 100);
  c.lineWidth = 7;
  c.lineCap = 'round';
  c.lineJoin = 'round';
  draw(c);
  const { data } = c.getImageData(0, 0, GRID, GRID);
  const filled: number[] = [];
  for (let k = 0; k < GRID * GRID; k += 1) if (data[k * 4 + 3] > 128) filled.push(k);
  if (filled.length === 0) return out;
  for (let i = 0; i < GLYPH_POINTS; i += 1) {
    // Step through the filled cells by the golden ratio, so points spread evenly.
    const k = filled[Math.floor(((i * 0.618034) % 1) * filled.length)];
    out[i * 3] = (((k % GRID) + hash(i)) / GRID - 0.5) * 1.44;
    out[i * 3 + 1] = ((Math.floor(k / GRID) + hash(i + 5)) / GRID - 0.5) * 1.44;
    out[i * 3 + 2] = (hash(i + 9) - 0.5) * 0.26;
  }
  return out;
}

function prefersReducedMotion(): boolean {
  try {
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  } catch {
    return true;
  }
}

export function AgentFigure({ role }: { role: RoleId }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const goToRef = useRef<(next: RoleId) => void>(() => {});
  const roleRef = useRef(role);

  useEffect(() => {
    roleRef.current = role;
    goToRef.current(role);
  }, [role]);

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext('2d');
    if (!canvas || !ctx) return undefined;

    const still = prefersReducedMotion();
    const targets = ROLES.map((r) => sample(GLYPHS[r.id]));
    const indexOf = (id: RoleId) => ROLES.findIndex((r) => r.id === id);
    let active = indexOf(roleRef.current);
    const pos = new Float32Array(targets[active]);
    let colours: number[][] = [];
    let glyphColour = [167, 139, 250];
    let width = 0;
    let height = 0;
    let dpr = 1;
    let time = 0;
    let burst = 0;
    let turn = 0;
    let aim = 0;
    let pointer: { x: number; y: number } | null = null;
    let visible = true;
    let frame = 0;
    let last = performance.now();

    // The tokens are light-dark() pairs, so let the browser resolve each one through `color`.
    const readColours = () => {
      colours = ROLES.map((r) => {
        canvas.style.color = `var(${ROLE_COLOUR[r.id]})`;
        const parts = getComputedStyle(canvas).color.match(/[\d.]+/g);
        return parts ? parts.slice(0, 3).map(Number) : [167, 139, 250];
      });
      canvas.style.color = '';
      if (still) glyphColour = colours[active];
    };

    const resize = () => {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = canvas.clientWidth;
      height = canvas.clientHeight;
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
    };

    const draw = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      if (!still) {
        time += dt;
        const target = targets[active];
        const step = dt * 60;
        for (let i = 0; i < GLYPH_POINTS; i += 1) {
          const ease = Math.min(1, (0.05 + hash(i + 11) * 0.07) * step);
          for (let a = i * 3; a < i * 3 + 3; a += 1) pos[a] += (target[a] - pos[a]) * ease;
        }
        glyphColour = glyphColour.map((v, j) => v + (colours[active][j] - v) * 0.07 * step);
        turn += (aim - turn) * 0.06;
        burst *= 0.93;
      }

      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, height);
      const scale = Math.min(width, height) * 0.46;
      const angle = Math.sin(time * 0.7) * 0.42 + turn;
      const ca = Math.cos(angle);
      const sa = Math.sin(angle);
      const glyphFill = `rgb(${glyphColour.map(Math.round).join(',')})`;

      const dot = (x: number, y: number, z: number, size: number, alpha: number) => {
        const persp = 2.8 / (2.8 + z);
        let px = width / 2 + x * scale * persp;
        let py = height / 2 + y * scale * persp;
        if (pointer) {
          const dx = px - pointer.x;
          const dy = py - pointer.y;
          const d = Math.hypot(dx, dy);
          if (d < 60 && d > 0.1) {
            const push = (1 - d / 60) * 20;
            px += (dx / d) * push;
            py += (dy / d) * push;
          }
        }
        ctx.globalAlpha = alpha;
        ctx.beginPath();
        ctx.arc(px, py, size * persp, 0, TAU);
        ctx.fill();
      };

      // One arc of the ring per role, turning slowly on a tilted plane.
      for (let i = 0; i < RING_POINTS; i += 1) {
        const arc = i % ROLES.length;
        const along = Math.floor(i / ROLES.length) / (RING_POINTS / ROLES.length);
        const lit = arc === active;
        const a = ((arc + along * 0.86) / ROLES.length) * TAU + time * 0.22;
        const r = 1.08 + (hash(i + 3) - 0.5) * (lit ? 0.12 : 0.05);
        const x0 = Math.cos(a) * r;
        const y0 = Math.sin(a) * r;
        const y1 = y0 * 0.42;
        const z = y0 * 0.9;
        const x = x0 * 0.94 - y1 * -0.34;
        const y = x0 * -0.34 + y1 * 0.94;
        ctx.fillStyle = `rgb(${colours[arc].join(',')})`;
        dot(x, y, z, lit ? 2.3 : 1.4, (lit ? 0.95 : 0.5) * (z > 0 ? 0.6 : 1));
      }

      ctx.fillStyle = glyphFill;
      for (let i = 0; i < GLYPH_POINTS; i += 1) {
        const spread = 1 + burst * (0.3 + hash(i + 21) * 0.7);
        const x = pos[i * 3] * spread;
        const y = pos[i * 3 + 1] * spread + Math.sin(time * 1.3 + i * 0.37) * 0.006;
        const z = pos[i * 3 + 2] * (1 + burst * 3);
        const depth = z * ca + x * sa;
        dot(x * ca - z * sa, y, depth, 1.1 + hash(i + 2) * 1.2, 0.55 + 0.4 * hash(i + 4));
      }
      ctx.globalAlpha = 1;
    };

    const loop = (now: number) => {
      frame = 0;
      if (!visible || document.hidden) return;
      draw(now);
      frame = requestAnimationFrame(loop);
    };
    const start = () => {
      if (still || frame) return;
      last = performance.now();
      frame = requestAnimationFrame(loop);
    };

    goToRef.current = (next) => {
      const index = indexOf(next);
      if (index === active) return;
      active = index;
      burst = 0.5;
      if (still) {
        pos.set(targets[active]);
        glyphColour = colours[active];
        burst = 0;
        draw(performance.now());
      }
    };

    readColours();
    glyphColour = colours[active];
    resize();
    draw(performance.now());

    const onMove = (event: PointerEvent) => {
      const box = canvas.getBoundingClientRect();
      pointer = { x: event.clientX - box.left, y: event.clientY - box.top };
      aim = (pointer.x / box.width - 0.5) * 0.7;
    };
    const onLeave = () => {
      pointer = null;
      aim = 0;
    };
    canvas.addEventListener('pointermove', onMove);
    canvas.addEventListener('pointerleave', onLeave);

    const sizes = new ResizeObserver(() => {
      resize();
      draw(performance.now());
    });
    sizes.observe(canvas);
    const themeChange = new MutationObserver(() => {
      readColours();
      draw(performance.now());
    });
    themeChange.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['data-theme'],
    });
    const view = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      if (visible) start();
    });
    view.observe(canvas);
    document.addEventListener('visibilitychange', start);
    start();

    return () => {
      cancelAnimationFrame(frame);
      goToRef.current = () => {};
      canvas.removeEventListener('pointermove', onMove);
      canvas.removeEventListener('pointerleave', onLeave);
      sizes.disconnect();
      themeChange.disconnect();
      view.disconnect();
      document.removeEventListener('visibilitychange', start);
    };
  }, []);

  return <canvas ref={canvasRef} className="agent-figure" aria-hidden="true" />;
}
