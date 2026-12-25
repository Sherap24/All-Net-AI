/** In a browser the file is downloaded. */
export async function shareResults(name: string, text: string, csv = false): Promise<void> {
  const url = URL.createObjectURL(new Blob([text], { type: csv ? 'text/csv' : 'application/json' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
