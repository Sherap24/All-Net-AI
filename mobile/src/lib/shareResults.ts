import { File, Paths } from 'expo-file-system';
import { isAvailableAsync, shareAsync } from 'expo-sharing';

/** Opens the phone's share sheet with the file: a spreadsheet, or feedback in builds that have no address to send it to. */
export async function shareResults(name: string, text: string, csv = false): Promise<void> {
  if (!(await isAvailableAsync())) throw new Error('This phone cannot share files.');
  const file = new File(Paths.cache, name);
  file.create({ overwrite: true });
  file.writeSync(text);
  await shareAsync(file.uri, csv ? { mimeType: 'text/csv', UTI: 'public.comma-separated-values-text', dialogTitle: 'Export your shots' } : { mimeType: 'application/json', UTI: 'public.json', dialogTitle: 'Send feedback' });
}
