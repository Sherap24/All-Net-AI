import * as ImagePicker from 'expo-image-picker';
import { Platform } from 'react-native';
import type { PickedVideo } from '../api/types';

function toPicked(a: ImagePicker.ImagePickerAsset): PickedVideo {
  const fromUri = a.uri.split('?')[0].split('/').pop() || '';
  const type = a.mimeType || (a.file && a.file.type) || 'video/mp4';
  const ext = type.includes('quicktime') ? 'mov' : (type.split('/')[1] || 'mp4');
  let name = a.fileName || (a.file && a.file.name) || (Platform.OS !== 'web' && fromUri.includes('.') ? fromUri : '');
  if (!name) name = `session.${ext}`;
  return {
    uri: a.uri,
    name,
    type,
    file: a.file ?? null,
    size: a.fileSize ?? (a.file ? a.file.size : null),
    durationMs: a.duration ?? null,
  };
}

export async function pickFromLibrary(): Promise<PickedVideo | null> {
  if (Platform.OS !== 'web') {
    const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!perm.granted) throw new Error('Allow photo library access in Settings to choose a video.');
  }
  const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['videos'], allowsEditing: false, quality: 1 });
  if (r.canceled || !r.assets?.length) return null;
  return toPicked(r.assets[0]);
}

export async function recordVideo(): Promise<PickedVideo | null> {
  if (Platform.OS !== 'web') {
    const perm = await ImagePicker.requestCameraPermissionsAsync();
    if (!perm.granted) throw new Error('Allow camera access in Settings to record a session.');
  }
  const r = await ImagePicker.launchCameraAsync({
    mediaTypes: ['videos'],
    videoMaxDuration: 20 * 60,
    videoQuality: ImagePicker.UIImagePickerControllerQualityType.High,
  });
  if (r.canceled || !r.assets?.length) return null;
  return toPicked(r.assets[0]);
}
