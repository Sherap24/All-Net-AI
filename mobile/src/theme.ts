export const colors = {
  bg: '#0B0D10',
  surface: '#14171C',
  surfaceAlt: '#1C2027',
  border: '#262B33',
  text: '#F2F4F7',
  textMuted: '#9AA3AF',
  textFaint: '#6B7380',
  accent: '#FF7A1A',
  accentDim: '#3A2414',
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
export const radius = { sm: 6, md: 10, lg: 14, pill: 999 };
export const maxContentWidth = 720;

export const font = {
  h1: { fontSize: 28, fontWeight: '800' as const, color: colors.text },
  h2: { fontSize: 20, fontWeight: '700' as const, color: colors.text },
  h3: { fontSize: 16, fontWeight: '700' as const, color: colors.text },
  body: { fontSize: 15, color: colors.text },
  small: { fontSize: 13, color: colors.textMuted },
  tiny: { fontSize: 11, color: colors.textFaint },
};
