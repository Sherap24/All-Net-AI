// Geometry for the painted shot arc on Today, free of React Native so it can be tested in Node.

export interface Pt {
  x: number;
  y: number;
}
export type Quad = [Pt, Pt, Pt];

/** The ball's flight from the left edge, over the top, and down into the rim, as one quadratic curve. */
export function shotArc(startX: number, apex: Pt, rim: Pt): Quad {
  const k = (rim.y - apex.y) / (rim.x - apex.x) ** 2;
  const y = (x: number) => apex.y + k * (x - apex.x) ** 2;
  const start = { x: startX, y: y(startX) };
  const midX = (startX + rim.x) / 2;
  return [start, { x: midX, y: start.y + 2 * k * (startX - apex.x) * (midX - startX) }, rim];
}

const lerp = (a: Pt, b: Pt, t: number): Pt => ({ x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t });

/** Splits the curve at t: the part already painted, and the part still to go. */
export function splitQuad([a, b, c]: Quad, t: number): [Quad, Quad] {
  const ab = lerp(a, b, t);
  const bc = lerp(b, c, t);
  const p = lerp(ab, bc, t);
  return [
    [a, ab, p],
    [p, bc, c],
  ];
}

export function toPath([a, b, c]: Quad): string {
  const f = (n: number) => n.toFixed(1);
  return `M${f(a.x)} ${f(a.y)} Q${f(b.x)} ${f(b.y)} ${f(c.x)} ${f(c.y)}`;
}

/** How far along the arc the ball is: 0 with no attempts, 1 once the goal is reached. */
export function goalFraction(attempts: number, goal: number): number {
  if (!(goal > 0) || !(attempts > 0)) return 0;
  return Math.min(1, attempts / goal);
}
