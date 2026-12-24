import type { SessionSummary } from '../api/types';
import type { RecapRow } from '../components/recap/RecapHero';
import { dayKey } from './activity';
import { computeStreak, KEEP_SHOTS, REST_MAX } from './streak';

const short = (iso: string) => new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });

/**
 * What one session did for the player's day, as recap rows: the ring, a banked rest day, the streak, and a record.
 * Sessions from earlier days only get the record row, if they set one.
 */
export function dayRows(all: SessionSummary[], id: string, goal: number, now = new Date()): RecapRow[] {
  const me = all.find((s) => s.id === id);
  if (!me?.stats) return [];
  const rows: RecapRow[] = [];
  const day = dayKey(new Date(me.created_at));
  const isToday = day === dayKey(now);
  const done = all.filter((s) => s.stats);
  if (isToday) {
    const sameDay = done.filter((s) => dayKey(new Date(s.created_at)) === day);
    const total = sameDay.reduce((n, s) => n + (s.stats?.attempts ?? 0), 0);
    const before = sameDay.filter((s) => s.created_at < me.created_at).reduce((n, s) => n + (s.stats?.attempts ?? 0), 0);
    const streak = computeStreak(done, goal, now);
    if (total >= goal) rows.push({ icon: 'checkmark-circle-outline', accent: true, title: 'Ring closed', sub: `${total} of ${goal} shots today`, testID: 'recap-ring' });
    else rows.push({ icon: 'ellipse-outline', title: `${total} of ${goal} shots today`, sub: `${goal - total} more closes the ring`, testID: 'recap-ring' });
    if (before < goal && total >= goal) {
      rows.push({ icon: 'flag-outline', title: 'Rest day banked', sub: streak.bank >= REST_MAX ? `You have ${REST_MAX} of ${REST_MAX}. A missed day uses one.` : `You have ${streak.bank} of ${REST_MAX}. A missed day uses one.`, testID: 'recap-rest' });
    }
    // Closing the ring keeps the day too, so a run of short sessions that reaches the goal still counts.
    const keptBefore = before >= goal || sameDay.some((s) => s.id !== me.id && s.created_at < me.created_at && (s.stats?.attempts ?? 0) >= KEEP_SHOTS);
    if (me.stats.attempts >= KEEP_SHOTS || keptBefore || total >= goal) {
      rows.push({ icon: 'flame-outline', title: `${streak.days}-day streak`, sub: keptBefore ? 'Already kept today by an earlier session' : 'This session kept it', testID: 'recap-streak' });
    } else {
      rows.push({ icon: 'flame-outline', title: 'Streak not kept yet', sub: `A session of ${KEEP_SHOTS} shots keeps it. This one had ${me.stats.attempts}.`, testID: 'recap-streak' });
    }
  }
  const earlier = done.filter((s) => s.id !== me.id && s.created_at < me.created_at);
  const prev = earlier.reduce<SessionSummary | null>((m, s) => ((s.stats?.made ?? 0) > (m?.stats?.made ?? 0) ? s : m), null);
  if (earlier.length && me.stats.made > (prev?.stats?.made ?? 0)) {
    rows.push({ icon: 'trophy-outline', title: 'Most makes in a session', sub: prev?.stats?.made ? `${me.stats.made}, up from ${prev.stats.made} on ${short(prev.created_at)}` : `${me.stats.made}`, testID: 'recap-record' });
  }
  return rows;
}
