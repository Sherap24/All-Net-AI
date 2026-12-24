// Design tokens. Direction: a painted neighbourhood court at golden hour. Orange sky, blue floor,
// yellow for the one main action, stencil numbers. The sky and court colours match the scenes in
// scripts/brand/scenes.mjs, so change them together and render again.
// See .claude/skills/all-net-ai-design/SKILL.md for how to use them.
export const colors = {
  bg: '#17397F',
  surface: '#21488F',
  surfaceAlt: '#2C559F',
  border: '#4A70B5',
  text: '#FFF3DC',
  textMuted: '#C9D5EC',
  textFaint: '#C0CDE8',
  accent: '#FFC72C',
  onAccent: '#0F1F47',
  accentDim: '#12295E',
  /** Golden hour sky, and the ink that sits on it. */
  sky: '#FF8F2E',
  onSky: '#0F1F47',
  /** Buildings on the Progress skyline, from the same city as the Welcome picture. */
  brick: '#D9482B',
  brickFar: '#E8622A',
  windowLit: '#FFD27A',
  windowDark: '#8F2A20',
  lot: '#C95A1C',
  /** Behind video, so footage keeps its own colours. */
  film: '#0A1330',
  /** Lower-emphasis yellows for the calendar. */
  accentLow: '#5D6F72',
  accentMid: '#B39A4E',
  streak: '#FFC72C',
  streakDim: '#12295E',
  made: '#4ADE80',
  madeDim: '#12493F',
  missed: '#FF8A78',
  missedDim: '#6A2140',
  uncertain: '#C3CDE2',
  uncertainDim: '#12295E',
  warn: '#FFC72C',
  warnDim: '#12295E',
  danger: '#FFA294',
};

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 };
export const radius = { sm: 8, md: 12, lg: 20, xl: 24, pill: 999 };
export const maxContentWidth = 720;
/** Tab bar height without the phone's own bottom inset. */
export const TAB_BAR_HEIGHT = 60;

/** Display faces, loaded in app/_layout.tsx. Always uppercase, except the tag. */
export const display = {
  heavy: 'BigShoulders_900Black',
  bold: 'BigShoulders_800ExtraBold',
  /** Stencil, for the one big number painted on a screen. */
  paint: 'BigShouldersStencil_900Black',
  /** Handstyle, for the word Airball only. */
  tag: 'SedgwickAveDisplay_400Regular',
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
