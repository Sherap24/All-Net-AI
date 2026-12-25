// Design tokens. Direction: "Scoreboard, quiet". Near-black surfaces, one volt accent, and the numbers do the
// talking. No mascot, illustration, gradient or glow. See .claude/skills/all-net-ai-design/SKILL.md.

/** The default theme. Volt is for today's target only: lit ring ticks, the streak flame, the main button, ring-closed days. */
export const volt = {
  /** Page background. */
  bg: '#0B0D10',
  /** Cards, secondary buttons, the review buttons. */
  surface: '#14181D',
  /** Chips, raised rows, unlit progress. */
  surfaceAlt: '#1B2026',
  /** Hairlines and dividers. */
  border: '#262C33',
  /** Rings around days, outlines that must meet 3:1 (WCAG 1.4.11). */
  outline: '#666E77',
  /** Unlit ring ticks. */
  unlit: '#2A3037',
  text: '#F2F3EF',
  textMuted: '#A2A8AE',
  /** Captions and axes. Still 5.8:1 on bg. */
  textFaint: '#868D95',
  accent: '#D7FF3F',
  onAccent: '#0B0D10',
  /** Behind video, so footage keeps its own colours. */
  film: '#050607',
  /** Outcomes never use the accent. Make, miss and can't tell differ by shape first, greyscale second. */
  made: '#F2F3EF',
  missed: '#A2A8AE',
  uncertain: '#868D95',
  /** Errors only. */
  danger: '#FF8A7A',
  dangerDim: '#3A1A18',
  /** The red of the record button. */
  record: '#F0443A',
  /** Quiet backgrounds for chips. Never coloured: the words and icons carry the meaning. */
  madeDim: '#1B2026',
  missedDim: '#1B2026',
  uncertainDim: '#1B2026',
  accentDim: '#1B2026',
  /** Waiting states (queued, preparing). Text colour, not a second accent. */
  warn: '#F2F3EF',
  warnDim: '#1B2026',
};

/** The icon's colours, kept as a drop-in alternative: swap `colors` for this object. */
export const orange: typeof volt = {
  ...volt,
  bg: '#0A0F1F',
  surface: '#121A30',
  surfaceAlt: '#1A2440',
  border: '#243052',
  outline: '#626F96',
  unlit: '#253154',
  text: '#FFF3E0',
  textMuted: '#B3BAD0',
  textFaint: '#929BB6',
  accent: '#FF8C2E',
  onAccent: '#10204A',
  made: '#FFF3E0',
  missed: '#B3BAD0',
  uncertain: '#929BB6',
  madeDim: '#1A2440',
  missedDim: '#1A2440',
  uncertainDim: '#1A2440',
  accentDim: '#1A2440',
  warn: '#FFF3E0',
  warnDim: '#1A2440',
};

export const colors = volt;

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 };
export const radius = { sm: 10, md: 14, lg: 16, xl: 24, pill: 999 };
export const maxContentWidth = 720;
/** Tab bar height without the phone's own bottom inset. */
export const TAB_BAR_HEIGHT = 64;
/** Side margin of every screen. */
export const MARGIN = 20;

/** Faces, loaded in app/_layout.tsx. Barlow Condensed for numbers and titles, Barlow for everything else. */
export const display = {
  /** Numbers and titles. */
  num: 'BarlowCondensed_600SemiBold',
  /** Kept as aliases so older call sites read the same face. */
  heavy: 'BarlowCondensed_600SemiBold',
  bold: 'BarlowCondensed_600SemiBold',
};

export const text = {
  regular: 'Barlow_400Regular',
  medium: 'Barlow_500Medium',
  semibold: 'Barlow_600SemiBold',
};

/** Tabular figures, so counting numbers do not jiggle. */
export const tnum = { fontVariant: ['tabular-nums' as const] };

/**
 * Type scale. Sentence case everywhere. Hero is one per screen and does not scale with the system font
 * (set maxFontSizeMultiplier={1} on it); everything else scales to at least 130%.
 */
export const font = {
  hero: { fontFamily: display.num, fontSize: 96, lineHeight: 92, color: colors.text, ...tnum },
  d2: { fontFamily: display.num, fontSize: 40, lineHeight: 42, color: colors.text, ...tnum },
  title: { fontFamily: display.num, fontSize: 28, lineHeight: 32, color: colors.text },
  d3: { fontFamily: display.num, fontSize: 26, lineHeight: 28, color: colors.text, ...tnum },
  /** Kept for older call sites: same as title. */
  display: { fontFamily: display.num, fontSize: 28, lineHeight: 32, color: colors.text },
  h1: { fontFamily: display.num, fontSize: 28, lineHeight: 32, color: colors.text },
  h2: { fontFamily: text.semibold, fontSize: 20, lineHeight: 25, color: colors.text },
  h3: { fontFamily: text.semibold, fontSize: 16, lineHeight: 22, color: colors.text },
  body: { fontFamily: text.regular, fontSize: 16, lineHeight: 22, color: colors.text },
  bodyStrong: { fontFamily: text.semibold, fontSize: 16, lineHeight: 22, color: colors.text },
  small: { fontFamily: text.medium, fontSize: 14, lineHeight: 19, color: colors.textMuted },
  tiny: { fontFamily: text.medium, fontSize: 12, lineHeight: 15, color: colors.textFaint },
  label: { fontFamily: text.medium, fontSize: 14, lineHeight: 19, color: colors.textMuted },
};
