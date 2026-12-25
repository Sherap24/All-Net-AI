import Constants from 'expo-constants';
import { File, Paths } from 'expo-file-system';
import { isAvailableAsync, shareAsync } from 'expo-sharing';
import { Platform } from 'react-native';
import { resultsFile, resultsName } from '../film/results';
import type { Film } from '../film/store';
import { installId } from './installId';

/** Opens the phone's share sheet with the results file. The player picks where it goes; the app sends nothing itself. */
export async function sendResults(films: Film[]): Promise<void> {
  if (!(await isAvailableAsync())) throw new Error('This phone cannot share files.');
  const now = new Date().toISOString();
  const file = new File(Paths.cache, resultsName(now));
  file.create({ overwrite: true });
  file.writeSync(resultsFile(films, { install: await installId(), app: Constants.expoConfig?.version ?? '', system: `${Platform.OS} ${Platform.Version}` }, now));
  await shareAsync(file.uri, { mimeType: 'application/json', UTI: 'public.json', dialogTitle: 'Send my results' });
}
