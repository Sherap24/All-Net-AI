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
import { colors, display, font, maxContentWidth, radius, space } from '../theme';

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
        pressed && { opacity: 0.8 },
        isDisabled && { opacity: 0.45 },
        style,
      ]}
    >
      {loading ? (
        <ActivityIndicator color={fg} />
      ) : (
        <View style={styles.btnRow}>
          {icon ? <Ionicons name={icon} size={small ? 16 : 18} color={fg} /> : null}
          <Text style={[styles.btnText, variant === 'primary' && !small && styles.btnTextPrimary, small && { fontSize: 14 }, { color: fg }]}>{title}</Text>
        </View>
      )}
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
      <Text style={{ color: colors.text, flex: 1 }}>{message}</Text>
    </View>
  );
}

export function LockedCard({ title, description, testID }: { title: string; description?: string; testID?: string }) {
  return (
    <Card style={styles.locked} testID={testID}>
      <View style={styles.btnRow}>
        <Ionicons name="lock-closed" size={16} color={colors.accent} />
        <Text style={[font.h3, { marginLeft: 6 }]}>{title}</Text>
        <View style={{ flex: 1 }} />
        <Chip text="Pro feature" color={colors.accent} bg={colors.accentDim} />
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
      <ActivityIndicator color={colors.accent} />
      <Text style={[font.small, { marginTop: space.sm }]}>{label}</Text>
    </View>
  );
}

export const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  scrollContent: { flexGrow: 1, alignItems: 'center' },
  column: { width: '100%', maxWidth: maxContentWidth, padding: space.lg, paddingBottom: space.xxl * 2 },
  btn: {
    minHeight: 52,
    borderRadius: 16,
    paddingHorizontal: space.lg,
    alignItems: 'center',
    justifyContent: 'center',
  },
  btnSmall: { minHeight: 44, paddingHorizontal: space.md, borderRadius: radius.md },
  btnRow: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  btnPrimary: { backgroundColor: colors.accent },
  btnSecondary: { backgroundColor: colors.surfaceAlt },
  btnGhost: { backgroundColor: 'transparent' },
  btnDanger: { backgroundColor: 'transparent', borderWidth: 1, borderColor: colors.missedDim },
  btnText: { fontSize: 16, fontWeight: '700' },
  btnTextPrimary: { fontFamily: display.heavy, fontSize: 20, fontWeight: 'normal', textTransform: 'uppercase', letterSpacing: 0.3 },
  label: { color: colors.textMuted, fontSize: 13, fontWeight: '600', marginBottom: 6 },
  input: {
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.md,
    color: colors.text,
    paddingHorizontal: space.md,
    paddingVertical: 12,
    fontSize: 16,
  },
  fieldError: { color: colors.danger, fontSize: 13, marginTop: 4 },
  checkRow: { flexDirection: 'row', gap: space.md, alignItems: 'flex-start', paddingVertical: space.sm },
  checkbox: {
    width: 24,
    height: 24,
    borderRadius: 6,
    borderWidth: 2,
    borderColor: colors.textFaint,
    alignItems: 'center',
    justifyContent: 'center',
    marginTop: 1,
  },
  checkboxOn: { backgroundColor: colors.accent, borderColor: colors.accent },
  card: {
    backgroundColor: colors.surface,
    borderRadius: radius.lg,
    padding: space.lg,
  },
  progressTrack: { height: 8, borderRadius: 4, backgroundColor: colors.surfaceAlt, overflow: 'hidden' },
  progressFill: { height: '100%', backgroundColor: colors.accent, borderRadius: 4 },
  stat: { flex: 1, alignItems: 'flex-start', minWidth: 64 },
  statValue: { fontFamily: display.heavy, fontSize: 28, lineHeight: 30, color: colors.text },
  statLabel: { fontSize: 12, color: colors.textMuted, marginTop: 2 },
  chip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: radius.pill,
    alignSelf: 'flex-start',
  },
  chipText: { fontSize: 12, fontWeight: '700' },
  errorBanner: {
    flexDirection: 'row',
    gap: space.sm,
    alignItems: 'center',
    backgroundColor: colors.missedDim,
    borderRadius: radius.md,
    padding: space.md,
    marginBottom: space.lg,
  },
  locked: { borderWidth: 1, borderStyle: 'dashed', borderColor: colors.border },
  sectionTitle: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginTop: space.xl,
    marginBottom: space.md,
  },
});
