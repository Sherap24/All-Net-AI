// The two painted scenes behind Today and Welcome, drawn as SVG so they can be changed and rendered again.
// render.mjs turns them into assets/court/*.
// CourtToday measures the rim in `park` (x 0.787, y 0.507), so keep it there.

export const PAINT = {
  sky: '#FF8F2E',
  court: '#17397F',
  key: '#D9482B',
  line: '#FFF3DC',
  ink: '#0F1F47',
  chain: '#E9EDF2',
  chainShade: '#7C8BA8',
};

/** Small seeded generator: the same picture every time. */
function rng(seed) {
  let a = seed;
  return () => {
    a = (a * 1664525 + 1013904223) >>> 0;
    return a / 4294967296;
  };
}

const defs = `
  <filter id="rough" x="-5%" y="-5%" width="110%" height="110%">
    <feTurbulence type="fractalNoise" baseFrequency=".018 .05" numOctaves="3" seed="4"/>
    <feDisplacementMap in="SourceGraphic" scale="16"/>
  </filter>
  <filter id="edge" x="-2%" y="-2%" width="104%" height="104%">
    <feTurbulence type="fractalNoise" baseFrequency=".05" numOctaves="2" seed="9"/>
    <feDisplacementMap in="SourceGraphic" scale="5"/>
  </filter>
  <filter id="worn" x="0" y="0" width="100%" height="100%">
    <feTurbulence type="fractalNoise" baseFrequency=".03 .22" numOctaves="4" seed="21"/>
    <feColorMatrix values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 -12 5.4"/>
    <feComposite in="SourceGraphic" operator="in"/>
  </filter>
  <filter id="grain" x="0" y="0" width="100%" height="100%">
    <feTurbulence type="fractalNoise" baseFrequency=".8" numOctaves="2" seed="2"/>
    <feColorMatrix values="0 0 0 0 .06  0 0 0 0 .1  0 0 0 0 .25  0 0 0 1.6 -.86"/>
  </filter>`;

const wrap = (body, w = 1080, h = 1920, x = 0, y = 0) =>
  `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="${x} ${y} ${w} ${h}" style="display:block"><defs>${defs}</defs>${body}</svg>`;

/** A chain net: strands that cross each other from ring to ring, drawn as links. */
function chainNet(cx, cy, rx, ry, height, strands, rows, width) {
  const at = (i, row) => {
    const t = row / rows;
    const a = ((i + (row % 2) / 2) / strands) * Math.PI * 2;
    const r = 1 - 0.46 * Math.sin((t * Math.PI) / 2);
    return [cx + Math.cos(a) * rx * r, cy + Math.sin(a) * ry * r + height * t, Math.sin(a)];
  };
  let back = '';
  let front = '';
  for (let row = 0; row < rows; row++) {
    for (let i = 0; i < strands; i++) {
      for (const j of row % 2 ? [i, i + 1] : [i, i - 1]) {
        const [x1, y1, z1] = at(i, row);
        const [x2, y2, z2] = at(j, row + 1);
        const d = `M${x1.toFixed(1)} ${y1.toFixed(1)}L${x2.toFixed(1)} ${y2.toFixed(1)}`;
        if (z1 + z2 < 0) back += d;
        else front += d;
      }
    }
  }
  const links = (d, dark, light) =>
    `<path d="${d}" stroke="${dark}" stroke-width="${width}"/><path d="${d}" stroke="${light}" stroke-width="${width * 0.62}" stroke-dasharray="${width * 1.1} ${width * 1.25}"/>`;
  return {
    back: `<g fill="none" stroke-linecap="round" opacity=".75">${links(back, PAINT.ink, PAINT.chainShade)}</g>`,
    front: `<g fill="none" stroke-linecap="round">${links(front, PAINT.ink, PAINT.chain)}</g>`,
  };
}

export function ball(x, y, r, turn = 0) {
  const s = r * 0.09;
  return `<g transform="translate(${x} ${y}) rotate(${turn})">
    <circle r="${r}" fill="#C4491D"/><path d="M${-r * 0.94} ${r * 0.34}A${r} ${r} 0 0 1 ${r * 0.5} ${-r * 0.86}A${r * 1.25} ${r * 1.25} 0 0 0 ${-r * 0.94} ${r * 0.34}Z" fill="#F0763A"/>
    <path d="M${-r} 0H${r}M0 ${-r}V${r}M${-r * 0.7} ${-r * 0.71}Q${-r * 0.1} 0 ${-r * 0.7} ${r * 0.71}M${r * 0.7} ${-r * 0.71}Q${r * 0.1} 0 ${r * 0.7} ${r * 0.71}" stroke="${PAINT.ink}" stroke-width="${s}" fill="none"/>
    <circle r="${r}" fill="none" stroke="${PAINT.ink}" stroke-width="${s * 1.3}"/></g>`;
}

/** A row of walk-ups: flat blocks with cornices, windows and a water tower. */
function blocks(base, seed, color, lit, dark, scale = 1, width = 1080) {
  const r = rng(seed);
  let out = '';
  let x = -30;
  while (x < width + 30) {
    const w = (120 + r() * 110) * scale;
    const h = (170 + r() * 190) * scale;
    const top = base - h;
    out += `<path fill="${color}" d="M${x} ${base}V${top}H${x - 7}V${top - 16}H${x + w + 7}V${top}H${x + w}V${base}Z"/>`;
    const cols = Math.max(2, Math.round(w / (46 * scale)));
    const gap = w / cols;
    for (let c = 0; c < cols; c++) {
      for (let y = top + 28 * scale; y < base - 40; y += 56 * scale) {
        out += `<rect x="${(x + gap * c + gap * 0.28).toFixed(1)}" y="${y.toFixed(1)}" width="${(gap * 0.44).toFixed(1)}" height="${30 * scale}" fill="${r() < 0.16 ? lit : dark}"/>`;
      }
    }
    if (r() < 0.2) {
      const t = x + w * 0.5;
      out += `<path fill="${color}" d="M${t - 26} ${top - 60}h52v-52l-26-24l-26 24ZM${t - 22} ${top - 60}l-6 48h7l5-48ZM${t + 22} ${top - 60}l6 48h-7l-5-48ZM${t - 3} ${top - 60}h6v48h-6Z"/>`;
    }
    x += w;
  }
  return out;
}

function fence(x1, x2, top, bottom) {
  let mesh = '';
  const h = bottom - top;
  for (let x = x1 - h; x < x2; x += 17) mesh += `M${x} ${bottom}l${h} ${-h}M${x} ${top}l${h} ${h}`;
  let posts = '';
  for (let x = x1; x <= x2; x += 216) posts += `M${x} ${top - 10}V${bottom}`;
  return `<clipPath id="f"><rect x="${x1}" y="${top}" width="${x2 - x1}" height="${h}"/></clipPath>
    <path clip-path="url(#f)" d="${mesh}" stroke="${PAINT.ink}" stroke-opacity=".5" stroke-width="2" fill="none"/>
    <path d="${posts}M${x1} ${top}H${x2}" stroke="${PAINT.ink}" stroke-width="8" fill="none"/>`;
}

/** Today: a neighbourhood court at golden hour. Number in the sky, words on the painted floor. */
export function park() {
  const p = PAINT;
  const rim = { x: 850, y: 973 };
  const net = chainNet(rim.x, rim.y + 5, 60, 13, 98, 9, 4, 6);
  return wrap(`
    <rect width="1080" height="1920" fill="${p.sky}"/>
    ${blocks(1420, 11, '#F2702A', '#FFD27A', '#DB561F', 0.92)}
    ${blocks(1440, 5, '#C23F22', '#FFC24D', '#8F2A20', 0.6)}
    ${fence(0, 1080, 1262, 1446)}
    <rect y="1436" width="1080" height="484" fill="${p.court}"/>
    <g filter="url(#edge)">
      <path fill="${p.key}" d="M150 1462H740L880 1590H60Z"/>
      <path fill="#F5B32E" d="M740 1462A170 40 0 0 1 880 1590Z"/>
      <g fill="none" stroke="${p.line}" stroke-width="9">
        <path d="M150 1462H740L880 1590H60Z"/>
        <path d="M740 1462C940 1462 1050 1580 880 1590"/>
        <path d="M0 1462H1080" stroke-width="7"/>
        <path d="M-20 1700C420 1720 1010 1690 1100 1500" stroke-width="11"/>
      </g>
    </g>
    <g filter="url(#worn)" opacity=".38"><rect y="1448" width="1080" height="290" fill="${p.court}"/></g>
    <path d="M1010 1500V1010Q1010 950 950 940" fill="none" stroke="${p.ink}" stroke-width="22"/>
    <path fill="${p.line}" stroke="${p.ink}" stroke-width="9" stroke-linejoin="round" d="M838 858L968 806L976 976L842 996Z"/>
    <path fill="none" stroke="${p.key}" stroke-width="9" d="M880 916L922 901L925 962L883 970Z"/>
    ${net.back}
    <ellipse cx="${rim.x}" cy="${rim.y}" rx="60" ry="13" fill="none" stroke="${p.ink}" stroke-width="17"/>
    <ellipse cx="${rim.x}" cy="${rim.y}" rx="60" ry="13" fill="none" stroke="${p.key}" stroke-width="9"/>
    ${net.front}
    <rect width="1080" height="1920" filter="url(#grain)" opacity=".16"/>
    <linearGradient id="end" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${p.court}" stop-opacity="0"/><stop offset="1" stop-color="${p.court}"/></linearGradient>
    <rect y="1640" width="1080" height="90" fill="url(#end)"/><rect y="1729" width="1080" height="191" fill="${p.court}"/>`);
}

/**
 * The app icon on a 1024 grid: a rim and a chain net, no ball. It stays inside r=312 of the centre
 * (Android's 66dp safe circle). `flat` is the one-colour version for themed icons.
 */
/** The launcher icon's colours: the black tile, orange rim and volt net of the quiet scoreboard look. */
export const ICON = { bg: '#0B0D10', rim: '#E8762C', net: '#D7FF3F' };

export function mark({ flat = null } = {}) {
  const p = PAINT;
  const net = 'M292 428L357 580L402 462L457 600L512 470L567 600L622 462L667 580L732 428M357 580L392 725L457 600L512 745L567 600L632 725L667 580';
  const strands = (color, width) => `<path d="${net}" stroke="${color}" stroke-width="${width}" fill="none" stroke-linecap="round" stroke-linejoin="round"/>`;
  const ring = (color, width) => `<ellipse cx="512" cy="392" rx="244" ry="78" stroke="${color}" stroke-width="${width}" fill="none"/>`;
  if (flat) return `<g transform="translate(512 512) rotate(-8) scale(.95) translate(-512 -536)">${strands(flat, 30)}${ring(flat, 58)}</g>`;
  return `<g transform="translate(512 512) rotate(-8) scale(.95) translate(-512 -536)">${strands(ICON.bg, 70)}${strands(ICON.net, 40)}${ring(ICON.bg, 104)}${ring(ICON.rim, 64)}</g>`;
}

/** Welcome, far layer: the block behind the park, down to the rolled edge of the painted floor (y 440 of 520). */
export function city(width = 1080) {
  const p = PAINT;
  return wrap(
    `<rect width="${width}" height="520" fill="${p.sky}"/>
    ${blocks(470, 23, '#F2702A', '#FFD27A', '#DB561F', 1.05, width)}
    ${blocks(470, 40, '#C23F22', '#FFC24D', '#8F2A20', 0.66, width)}
    <g filter="url(#rough)"><path d="M-60 440L${width * 0.3} 430L${width * 0.6} 442L${width + 60} 428V600H-60Z" fill="${p.court}"/></g>
    <rect y="490" width="${width}" height="30" fill="${p.court}"/>`,
    width,
    520,
  );
}

/** Welcome, near layer: right under the rim, with a chain net. Transparent, 880 x 960, and it bleeds off the right edge. */
export function hoop({ withBall = true } = {}) {
  const p = PAINT;
  const net = chainNet(560, 800, 292, 74, 430, 12, 5, 21);
  return wrap(
    `<path d="M520 420L1230 312V806L520 760Z" fill="${p.line}" stroke="${p.ink}" stroke-width="22" stroke-linejoin="round"/>
    <path d="M690 520L960 490V740L690 730Z" fill="none" stroke="${p.key}" stroke-width="24"/>
    ${net.back}
    <path d="M268 790A292 74 0 0 1 852 790" fill="none" stroke="${p.ink}" stroke-width="54"/>
    <path d="M268 790A292 74 0 0 1 852 790" fill="none" stroke="#A93320" stroke-width="32"/>
    ${withBall ? ball(545, 640, 178, -24) : ''}
    <path d="M268 790A292 74 0 0 0 852 790" fill="none" stroke="${p.ink}" stroke-width="54" stroke-linecap="round"/>
    <path d="M268 790A292 74 0 0 0 852 790" fill="none" stroke="${p.key}" stroke-width="32" stroke-linecap="round"/>
    ${net.front}`,
    880,
    960,
    220,
    310,
  );
}
