import { Ionicons } from '@expo/vector-icons';
import { router } from 'expo-router';
import React, { useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Switch, Text, View } from 'react-native';
import { api } from '../../src/api/client';
import type { PlanInfo, PlansResponse } from '../../src/api/types';
import { useAuth } from '../../src/auth/AuthContext';
import { Button, ErrorBanner, Screen } from '../../src/components/ui';
import { confirmAsync } from '../../src/lib/dialogs';
import { GOAL_OPTIONS } from '../../src/lib/prefs';
import { useDailyGoal } from '../../src/lib/useDailyGoal';
import { colors, display, font, space, text, tnum } from '../../src/theme';

const FEATURE_LABELS: Record<string, string> = {
  upload_analysis: 'Upload & analyze sessions',
  session_history: 'Unlimited session history',
  basic_insights: 'Attempts, makes, misses & make %',
  shot_review: 'Review and correct shots',
  form_metrics: 'Form metrics per shot',
  trends: 'Multi-session trends',
  shot_clips: 'Shot clips & annotated video',
  advanced_insights: 'Advanced insights',
};

function featureText(f: PlanInfo['features'][number]): string {
  if (typeof f === 'string') return FEATURE_LABELS[f] || f.replace(/_/g, ' ');
  const key = f.key || f.id || '';
  return f.label || f.name || f.description || FEATURE_LABELS[key] || key.replace(/_/g, ' ');
}

/** The plan in words, with what it costs right now. */
function planLine(plan: string, source: string, trialEnds?: string | null): string {
  const name = plan === 'pro' ? 'Pro' : 'Free';
  if (source === 'beta') return `${name}, free during the beta`;
  if (source === 'trial') return trialEnds ? `${name} trial until ${new Date(trialEnds).toLocaleDateString()}` : `${name} trial`;
  return `${name} plan`;
}

function Row({ title, onPress, testID, open, danger, busy, link }: { title: string; onPress: () => void; testID: string; /** Set on rows that unfold in place. */ open?: boolean; danger?: boolean; busy?: boolean; link?: boolean }) {
  const fg = danger ? colors.danger : colors.text;
  return (
    <Pressable
      testID={testID}
      accessibilityRole={link ? 'link' : 'button'}
      accessibilityState={{ expanded: open, busy: !!busy, disabled: !!busy }}
      disabled={busy}
      onPress={onPress}
      style={({ pressed }) => [styles.row, pressed && { backgroundColor: colors.surface }]}
    >
      <Text style={[styles.rowText, { color: fg }]}>{title}</Text>
      {busy ? <ActivityIndicator color={fg} /> : <Ionicons name={open === undefined ? 'chevron-forward' : open ? 'chevron-up' : 'chevron-down'} size={18} color={colors.textMuted} />}
    </Pressable>
  );
}

export default function Profile() {
  const { user, setUser, logout } = useAuth();
  const [plans, setPlans] = useState<PlansResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [showPlans, setShowPlans] = useState(false);
  const [goal, setGoal] = useDailyGoal();

  useEffect(() => {
    api.plans().then(setPlans).catch(() => setPlans(null));
  }, []);

  if (!user) {
    return (
      <Screen testID="screen-profile">
        <Text style={font.h1}>You're offline</Text>
        <Text style={[font.body, { color: colors.textMuted, marginTop: space.sm, marginBottom: space.xl }]}>
          Your profile loads once this phone can reach the server.
        </Text>
        <View style={{ gap: space.md }}>
          <Button testID="profile-server" title="Server" variant="secondary" onPress={() => router.push('/server')} />
          <Button testID="profile-logout" title="Log out" icon="log-out-outline" variant="secondary" onPress={() => void logout()} />
        </View>
      </Screen>
    );
  }

  const toggleTraining = async (v: boolean) => {
    setSaving(true);
    setError(null);
    try {
      setUser(await api.updateMe({ consent_training: v }));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  const onLogout = async () => {
    await logout();
  };

  const onDelete = async () => {
    const ok = await confirmAsync(
      'Delete your account?',
      'This permanently deletes your account, all sessions, corrections and stored files. This cannot be undone.',
      'Delete account',
      true,
    );
    if (!ok) return;
    setDeleting(true);
    try {
      await api.deleteMe();
      await logout();
    } catch (e) {
      setError((e as Error).message);
      setDeleting(false);
    }
  };

  return (
    <Screen testID="screen-profile" contentStyle={{ paddingHorizontal: 20 }}>
      <Text style={styles.name} testID="profile-name" accessibilityRole="header" numberOfLines={2} adjustsFontSizeToFit maxFontSizeMultiplier={1.2}>{user.display_name || user.email}</Text>
      <Text style={styles.sub} testID="profile-plan-badge">{planLine(user.plan, user.plan_source, user.trial_ends_at)}</Text>
      <Text style={styles.sub} testID="profile-email">{user.email}</Text>

      <View style={{ marginTop: space.xl }} testID="profile-goal">
        <Text style={styles.h2}>Daily goal</Text>
        <Text style={[styles.sub, { marginBottom: space.md }]}>Shots a day to close the ring. Closing it banks a rest day (up to 2). Any session of 10 shots keeps your streak.</Text>
        <View style={{ flexDirection: 'row', gap: 8 }} testID="profile-goal-picker" accessibilityRole="radiogroup">
          {GOAL_OPTIONS.map((g) => {
            const on = g === goal;
            return (
              <Pressable
                key={g}
                testID={`profile-goal-picker-${g}`}
                accessibilityRole="radio"
                accessibilityState={{ checked: on, selected: on }}
                accessibilityLabel={`${g} shots a day`}
                onPress={() => void setGoal(g)}
                style={({ pressed }) => [styles.goal, on && styles.goalOn, pressed && { transform: [{ scale: 0.97 }] }]}
              >
                <Text style={styles.goalNum} maxFontSizeMultiplier={1.2}>{g}</Text>
                <Text style={font.small} maxFontSizeMultiplier={1.3}>shots</Text>
              </Pressable>
            );
          })}
        </View>
      </View>

      <View style={{ marginTop: space.xl }}>
        <ErrorBanner message={error} />
        <View style={[styles.row, { paddingVertical: 14 }]}>
          <View style={{ flex: 1 }}>
            <Text style={styles.rowText}>Help train shot detection</Text>
            <Text style={[styles.sub, { marginTop: 2 }]}>
              {user.consent_training
                ? 'Airball keeps your videos and corrections to learn from. Turn this off and new uploads are deleted after analysis.'
                : 'Off, so each upload is deleted after analysis. A marked-up copy and shot clips stay until you delete the session.'}
            </Text>
          </View>
          <Switch
            testID="profile-training-toggle"
            accessibilityLabel="Help train shot detection with my videos and corrections"
            value={user.consent_training}
            onValueChange={toggleTraining}
            disabled={saving}
            trackColor={{ true: colors.text, false: colors.surfaceAlt }}
            thumbColor={colors.textMuted}
            {...({ activeThumbColor: colors.bg } as object)}
          />
        </View>
        {plans ? <Row testID="profile-plans-toggle" title="What's in each plan" open={showPlans} onPress={() => setShowPlans(!showPlans)} /> : null}
        {plans && showPlans ? (
          <View style={{ paddingBottom: space.lg, gap: space.lg }} testID="profile-plans">
            {plans.plans.map((p) => (
              <View key={p.id}>
                <Text style={[font.h3, { marginBottom: 4 }]}>{p.name}{p.id === user.plan ? ', your plan' : ''}</Text>
                {p.features.map((f, i) => (
                  <View key={i} style={{ flexDirection: 'row', gap: space.sm, paddingVertical: 3 }}>
                    <Ionicons name="checkmark" size={18} color={colors.text} />
                    <Text style={[styles.sub, { color: colors.text, flex: 1 }]}>{featureText(f)}</Text>
                  </View>
                ))}
              </View>
            ))}
            {plans.beta_all_pro ? <Text style={styles.sub}>During the beta everyone gets Pro. No payment needed.</Text> : null}
          </View>
        ) : null}
        <Row testID="profile-sample" title="Sample session" onPress={() => router.push('/sample')} />
        <Row testID="profile-server" title="Server" onPress={() => router.push('/server')} />
        <Row testID="profile-privacy" title="Privacy and beta terms" link onPress={() => router.push('/privacy')} />
        <Row testID="profile-logout" title="Log out" onPress={onLogout} />
        <Row testID="profile-delete" title="Delete account" danger busy={deleting} onPress={onDelete} />
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  name: { fontFamily: display.num, fontSize: 40, lineHeight: 44, color: colors.text, marginTop: space.lg },
  h2: { fontFamily: text.semibold, fontSize: 20, lineHeight: 25, color: colors.text },
  sub: { fontFamily: text.medium, fontSize: 14, lineHeight: 20, color: colors.textMuted },
  goal: { flex: 1, minHeight: 88, borderRadius: 14, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.surface, borderWidth: 1.5, borderColor: colors.border },
  goalOn: { borderColor: colors.text, backgroundColor: colors.surfaceAlt },
  goalNum: { fontFamily: display.num, fontSize: 40, lineHeight: 44, color: colors.text, ...tnum },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.lg, minHeight: 58, borderTopWidth: 1, borderColor: colors.border },
  rowText: { flex: 1, fontFamily: text.semibold, fontSize: 16, color: colors.text },
});
