import AsyncStorage from '@react-native-async-storage/async-storage';

const KEY = 'allnet_install_v1';

/** Random, made the first time results are sent, and gone when the app is removed. Says nothing about the phone or its owner. */
export async function installId(): Promise<string> {
  const saved = await AsyncStorage.getItem(KEY).catch(() => null);
  if (saved && /^[a-z0-9]{16}$/.test(saved)) return saved;
  const id = Array.from({ length: 16 }, () => Math.floor(Math.random() * 36).toString(36)).join('');
  await AsyncStorage.setItem(KEY, id).catch(() => {});
  return id;
}
