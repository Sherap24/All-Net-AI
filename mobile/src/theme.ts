// Design tokens. Direction: dark court, one loud volt accent, condensed display type.
// See .claude/skills/all-net-ai-design/SKILL.md for how to use them.
export const colors = {
  bg: '#0B0D10',
  surface: '#14181D',
  surfaceAlt: '#1A1F25',
  border: '#242A31',
  text: '#F2F3EF',
  textMuted: '#9AA0A6',
  textFaint: '#7E868F',
  accent: '#D7FF3F',
  onAccent: '#0B0D10',
  accentDim: '#1E2A12',
  streak: '#FFB020',
  streakDim: '#2A2410',
  made: '#22C55E',
  madeDim: '#12301E',
  missed: '#EF4444',
  missedDim: '#3A1616',
  uncertain: '#8B95A3',
  uncertainDim: '#242930',
  warn: '#F59E0B',
  danger: '#EF4444',
};

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 };
export const radius = { sm: 8, md: 12, lg: 20, xl: 24, pill: 999 };
export const maxContentWidth = 720;
/** Tab bar height without the phone's own bottom inset. */
export const TAB_BAR_HEIGHT = 60;

/** Condensed display face, loaded in app/_layout.tsx. Always uppercase. */
export const display = {
  heavy: 'BarlowCondensed_800ExtraBold',
  bold: 'BarlowCondensed_700Bold',
};

export const font = {
  display: { fontFamily: display.heavy, fontSize: 34, lineHeight: 36, color: colors.text, textTransform: 'uppercase' as const },
  h1: { fontFamily: display.heavy, fontSize: 34, lineHeight: 36, color: colors.text, textTransform: 'uppercase' as const },
  h2: { fontFamily: display.bold, fontSize: 22, lineHeight: 26, color: colors.text, textTransform: 'uppercase' as const },
  h3: { fontSize: 16, fontWeight: '700' as const, color: colors.text },
  body: { fontSize: 15, color: colors.text },
  small: { fontSize: 13, color: colors.textMuted },
  tiny: { fontSize: 11, color: colors.textFaint },
  label: { fontSize: 13, fontWeight: '600' as const, color: colors.textMuted },
};
