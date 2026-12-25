import { File, Paths } from 'expo-file-system';
import { isAvailableAsync, shareAsync } from 'expo-sharing';

/** Opens the phone's share sheet with the file. For builds that have no address to send feedback to. */
export async function shareResults(name: string, text: string): Promise<void> {
  if (!(await isAvailableAsync())) throw new Error('This phone cannot share files.');
  const file = new File(Paths.cache, name);
  file.create({ overwrite: true });
  file.writeSync(text);
  await shareAsync(file.uri, { mimeType: 'application/json', UTI: 'public.json', dialogTitle: 'Send feedback' });
}
