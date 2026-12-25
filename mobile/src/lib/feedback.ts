import AsyncStorage from '@react-native-async-storage/async-storage';
import Constants from 'expo-constants';
import { Platform } from 'react-native';
import { feedbackAnswer, resultsFile, resultsName } from '../film/results';
import { films } from '../film/store';
import { installId } from './installId';
import { shareResults } from './shareResults';

// Written out in full because it is replaced at bundle time.
const url = (process.env.EXPO_PUBLIC_FEEDBACK_URL ?? '').trim();
/** The build knows where to send feedback (feedback/README.md). Without it, sending opens the share screen. */
export const SENDS_ITSELF = url !== '';

const DRAFT = 'allnet_feedback_draft_v1';
const TIMEOUT_MS = 30000;

export const loadDraft = (): Promise<string> => AsyncStorage.getItem(DRAFT).then((v) => v ?? '', () => '');
export const saveDraft = (note: string): Promise<void> => (note ? AsyncStorage.setItem(DRAFT, note) : AsyncStorage.removeItem(DRAFT)).catch(() => {});

/** Sends what the player wrote together with their results. Throws a message for the player when it did not arrive. */
export async function sendFeedback(note: string): Promise<void> {
  const now = new Date().toISOString();
  const from = {
    install: await installId(),
    app: Constants.expoConfig?.version ?? '',
    system: Platform.OS === 'web' ? 'web' : `${Platform.OS} ${Platform.Version}`,
  };
  const body = resultsFile(await films.list(), from, now, note.trim());
  if (!SENDS_ITSELF) return shareResults(resultsName(now), body);

  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), TIMEOUT_MS);
  let answer: string | null = null;
  try {
    // Plain text, because the script on the other end cannot answer the question browsers ask first about JSON.
    const res = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'text/plain;charset=utf-8' }, body, credentials: 'omit', signal: ctl.signal });
    if (res.ok) answer = await res.text();
  } catch {
    throw new Error("That didn't send. Check your internet and try again. Your words are saved.");
  } finally {
    clearTimeout(timer);
  }
  const problem = feedbackAnswer(answer);
  if (problem) throw new Error(problem);
}
