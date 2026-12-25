import { Ionicons } from '@expo/vector-icons';
import React from 'react';
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleProp,
  StyleSheet,
  Text,
  TextInput,
  TextInputProps,
  View,
  ViewStyle,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { MARGIN, colors, font, maxContentWidth, radius, space, text } from '../theme';

export type IconName = React.ComponentProps<typeof Ionicons>['name'];

/** Page container: dark bg, centered max-width column so it looks right on desktop web. */
export function Screen({
  children,
  scroll = true,
  refreshControl,
  testID,
  edges = ['top'],
  contentStyle,
}: {
  children: React.ReactNode;
  scroll?: boolean;
  refreshControl?: React.ReactElement<any>;
  testID?: string;
  edges?: Array<'top' | 'bottom' | 'left' | 'right'>;
  contentStyle?: StyleProp<ViewStyle>;
}) {
  const inner = <View style={[styles.column, contentStyle]}>{children}</View>;
  return (
    <SafeAreaView style={styles.safe} edges={edges} testID={testID}>
      {scroll ? (
        <ScrollView
          contentContainerStyle={styles.scrollContent}
          refreshControl={refreshControl}
          keyboardShouldPersistTaps="handled"
        >
          {inner}
        </ScrollView>
      ) : (
        <View style={styles.scrollContent}>{inner}</View>
      )}
    </SafeAreaView>
  );
}

type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger';

export function Button({
  title,
  onPress,
  variant = 'primary',
  disabled,
  loading,
  icon,
  testID,
  accessibilityLabel,
  style,
  small,
}: {
  title: string;
  onPress: () => void;
  variant?: ButtonVariant;
  disabled?: boolean;
  loading?: boolean;
  icon?: IconName;
  testID: string;
  accessibilityLabel?: string;
  style?: StyleProp<ViewStyle>;
  small?: boolean;
}) {
  const isDisabled = disabled || loading;
  const fg = variant === 'primary' ? colors.onAccent : variant === 'danger' ? colors.danger : colors.text;
  // One volt button per screen: the main action.
  return (
    <Pressable
      testID={testID}
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel || title}
      accessibilityState={{ disabled: !!isDisabled, busy: !!loading }}
      disabled={isDisabled}
      onPress={onPress}
      style={({ pressed }) => [
        styles.btn,
        small && styles.btnSmall,
        variant === 'primary' && styles.btnPrimary,
        variant === 'secondary' && styles.btnSecondary,
        variant === 'ghost' && styles.btnGhost,
        variant === 'danger' && styles.btnDanger,
        pressed && { transform: [{ scale: 0.97 }] },
        isDisabled && { opacity: 0.45 },
        style,
      ]}
    >
      {loading ? (
        <ActivityIndicator color={fg} />
      ) : (
        <View style={styles.btnRow}>
          {icon ? <Ionicons name={icon} size={small ? 18 : 20} color={fg} /> : null}
          <Text style={[styles.btnText, small && { fontSize: 15 }, variant === 'ghost' && { fontFamily: text.medium, color: colors.textMuted }, { color: variant === 'ghost' ? colors.textMuted : fg }]} maxFontSizeMultiplier={1.15}>
            {title}
          </Text>
        </View>
      )}
    </Pressable>
  );
}

/** The fixed area under a screen's scroll view, for its one or two actions. */
export function Footer({ children, row, testID, style }: { children: React.ReactNode; row?: boolean; testID?: string; style?: StyleProp<ViewStyle> }) {
  return (
    <View style={[styles.footer, style]} testID={testID}>
      <View style={[styles.footerInner, row && { flexDirection: 'row' }]}>{children}</View>
    </View>
  );
}

/** A round 48 icon button, such as close or the profile initials. */
export function IconButton({ icon, onPress, testID, accessibilityLabel, plain, children }: { icon?: IconName; onPress: () => void; testID: string; accessibilityLabel: string; plain?: boolean; children?: React.ReactNode }) {
  return (
    <Pressable
      testID={testID}
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      onPress={onPress}
      hitSlop={4}
      style={({ pressed }) => [styles.iconBtn, plain && { backgroundColor: 'transparent' }, pressed && { transform: [{ scale: 0.97 }], backgroundColor: colors.surfaceAlt }]}
    >
      {icon ? <Ionicons name={icon} size={22} color={colors.text} /> : children}
    </Pressable>
  );
}

export function Field({
  label,
  testID,
  error,
  hint,
  ...rest
}: TextInputProps & { label: string; testID: string; error?: string | null; hint?: string }) {
  return (
    <View style={{ marginBottom: space.lg }}>
      <Text style={styles.label}>{label}</Text>
      <TextInput
        testID={testID}
        accessibilityLabel={label}
        placeholderTextColor={colors.textFaint}
        style={[styles.input, error ? { borderColor: colors.danger } : null]}
        {...rest}
      />
      {hint ? <Text style={[font.tiny, { marginTop: 4 }]}>{hint}</Text> : null}
      {error ? <Text style={styles.fieldError}>{error}</Text> : null}
    </View>
  );
}

export function Checkbox({
  checked,
  onChange,
  label,
  description,
  testID,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: string;
  description?: string;
  testID: string;
}) {
  return (
    <Pressable
      testID={testID}
      accessibilityRole="checkbox"
      accessibilityState={{ checked }}
      accessibilityLabel={label}
      onPress={() => onChange(!checked)}
      style={styles.checkRow}
    >
      <View style={[styles.checkbox, checked && styles.checkboxOn]}>
        {checked ? <Ionicons name="checkmark" size={16} color={colors.onAccent} /> : null}
      </View>
      <View style={{ flex: 1 }}>
        <Text style={font.body}>{label}</Text>
        {description ? <Text style={[font.small, { marginTop: 2 }]}>{description}</Text> : null}
      </View>
    </Pressable>
  );
}

export function Card({ children, style, testID }: { children: React.ReactNode; style?: StyleProp<ViewStyle>; testID?: string }) {
  return (
    <View style={[styles.card, style]} testID={testID}>
      {children}
    </View>
  );
}

export function ProgressBar({ value, testID }: { value: number; testID?: string }) {
  const pct = Math.max(0, Math.min(1, value || 0)) * 100;
  return (
    <View
      style={styles.progressTrack}
      testID={testID}
      accessibilityRole="progressbar"
      accessibilityValue={{ min: 0, max: 100, now: Math.round(pct) }}
    >
      <View style={[styles.progressFill, { width: `${pct}%` }]} />
    </View>
  );
}

export function Stat({ label, value, color, testID }: { label: string; value: string; color?: string; testID?: string }) {
  return (
    <View style={styles.stat} testID={testID}>
      <Text style={[styles.statValue, color ? { color } : null]}>{value}</Text>
      <Text style={styles.statLabel}>{label}</Text>
    </View>
  );
}

export function Chip({ text, color, bg, icon, testID }: { text: string; color: string; bg: string; icon?: IconName; testID?: string }) {
  return (
    <View style={[styles.chip, { backgroundColor: bg }]} testID={testID}>
      {icon ? <Ionicons name={icon} size={12} color={color} /> : null}
      <Text style={[styles.chipText, { color }]}>{text}</Text>
    </View>
  );
}

export function ErrorBanner({ message, testID = 'error-banner' }: { message: string | null | undefined; testID?: string }) {
  if (!message) return null;
  return (
    <View style={styles.errorBanner} testID={testID} accessibilityRole="alert">
      <Ionicons name="alert-circle" size={18} color={colors.danger} />
      <Text style={[font.body, { flex: 1 }]}>{message}</Text>
    </View>
  );
}

export function LockedCard({ title, description, testID }: { title: string; description?: string; testID?: string }) {
  return (
    <Card style={styles.locked} testID={testID}>
      <View style={styles.btnRow}>
        <Ionicons name="lock-closed-outline" size={16} color={colors.text} />
        <Text style={[font.h3, { marginLeft: 6 }]}>{title}</Text>
        <View style={{ flex: 1 }} />
        <Chip text="Pro" color={colors.text} bg={colors.surfaceAlt} />
      </View>
      {description ? <Text style={[font.small, { marginTop: space.sm }]}>{description}</Text> : null}
    </Card>
  );
}

export function SectionTitle({ children, right }: { children: React.ReactNode; right?: React.ReactNode }) {
  return (
    <View style={styles.sectionTitle}>
      <Text style={font.h2}>{children}</Text>
      {right}
    </View>
  );
}

export function Loading({ label = 'Loading…' }: { label?: string }) {
  return (
    <View style={{ padding: space.xxl, alignItems: 'center' }} testID="loading">
      <ActivityIndicator color={colors.textMuted} />
      <Text style={[font.small, { marginTop: space.sm }]}>{label}</Text>
    </View>
  );
}

export const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  scrollContent: { flexGrow: 1, alignItems: 'center' },
  column: { width: '100%', maxWidth: maxContentWidth, paddingHorizontal: MARGIN, paddingTop: space.lg, paddingBottom: space.xxl * 2 },
  btn: {
    minHeight: 56,
    borderRadius: radius.md,
    paddingHorizontal: space.lg,
    alignItems: 'center',
    justifyContent: 'center',
  },
  btnSmall: { minHeight: 48, paddingHorizontal: space.md, borderRadius: radius.sm },
  btnRow: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  btnPrimary: { backgroundColor: colors.accent },
  btnSecondary: { backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border },
  btnGhost: { backgroundColor: 'transparent', minHeight: 48 },
  btnDanger: { backgroundColor: 'transparent', borderWidth: 1, borderColor: colors.border },
  btnText: { fontFamily: text.semibold, fontSize: 17 },
  footer: { width: '100%', alignItems: 'center', backgroundColor: colors.bg, borderTopWidth: 1, borderColor: colors.border },
  footerInner: { width: '100%', maxWidth: maxContentWidth, paddingHorizontal: MARGIN, paddingTop: 12, paddingBottom: 12, gap: 10 },
  iconBtn: { width: 48, height: 48, borderRadius: 24, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.surface },
  label: { fontFamily: text.medium, color: colors.textMuted, fontSize: 14, marginBottom: 6 },
  input: {
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.outline,
    borderRadius: radius.sm,
    color: colors.text,
    paddingHorizontal: space.md,
    paddingVertical: 12,
    minHeight: 48,
    fontSize: 16,
    fontFamily: text.regular,
  },
  fieldError: { fontFamily: text.medium, color: colors.danger, fontSize: 14, marginTop: 4 },
  checkRow: { flexDirection: 'row', gap: space.md, alignItems: 'flex-start', paddingVertical: space.sm, minHeight: 48 },
  checkbox: {
    width: 24,
    height: 24,
    borderRadius: 6,
    borderWidth: 2,
    borderColor: colors.outline,
    alignItems: 'center',
    justifyContent: 'center',
    marginTop: 1,
  },
  checkboxOn: { backgroundColor: colors.text, borderColor: colors.text },
  card: {
    backgroundColor: colors.surface,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.border,
    padding: space.lg,
  },
  progressTrack: { height: 6, borderRadius: 3, backgroundColor: colors.surfaceAlt, overflow: 'hidden' },
  progressFill: { height: '100%', backgroundColor: colors.text, borderRadius: 3 },
  stat: { flex: 1, alignItems: 'flex-start', minWidth: 64 },
  statValue: { fontFamily: font.d3.fontFamily, fontSize: 26, lineHeight: 30, color: colors.text, fontVariant: ['tabular-nums'] },
  statLabel: { fontFamily: text.medium, fontSize: 14, color: colors.textMuted, marginTop: 2 },
  chip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: radius.sm,
    alignSelf: 'flex-start',
  },
  chipText: { fontFamily: text.semibold, fontSize: 13 },
  errorBanner: {
    flexDirection: 'row',
    gap: space.sm,
    alignItems: 'center',
    backgroundColor: colors.dangerDim,
    borderRadius: radius.sm,
    padding: space.md,
    marginBottom: space.lg,
  },
  locked: { borderStyle: 'dashed', borderColor: colors.outline },
  sectionTitle: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginTop: space.xl,
    marginBottom: space.sm,
  },
});
