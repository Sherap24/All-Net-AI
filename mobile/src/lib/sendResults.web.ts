import Constants from 'expo-constants';
import { resultsFile, resultsName } from '../film/results';
import type { Film } from '../film/store';
import { installId } from './installId';

/** In a browser the results file is downloaded. */
export async function sendResults(films: Film[]): Promise<void> {
  const now = new Date().toISOString();
  const text = resultsFile(films, { install: await installId(), app: Constants.expoConfig?.version ?? '', system: 'web' }, now);
  const url = URL.createObjectURL(new Blob([text], { type: 'application/json' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = resultsName(now);
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
