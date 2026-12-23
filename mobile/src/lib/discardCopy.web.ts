/** The browser holds a chosen file only while its address is in use. */
export function discardCopy(uri: string): void {
  if (uri.startsWith('blob:')) URL.revokeObjectURL(uri);
}
