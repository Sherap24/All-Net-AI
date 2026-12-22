import { Ionicons } from '@expo/vector-icons';
import { router } from 'expo-router';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Image, Linking, Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import { fit, tally, tallyLine } from '../../film/model';
import { type Film, films } from '../../film/store';
import { fmtDateTime, fmtDuration } from '../../lib/format';
import { CaptureError, pickFromLibrary, recoverPendingVideo, takeRecoveredVideo } from '../../lib/pickVideo';
import { useOnFocus } from '../../lib/useOnFocus';
import type { PickedVideo } from '../../api/types';
import { colors, display, font, space } from '../../theme';
import { SetupTips } from '../SetupTips';
import { Button, ErrorBanner, Loading, SectionTitle } from '../ui';

const size = (bytes: number) => (bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(bytes / 1e6))} MB`);

/** Film yourself or bring in a video, and the videos already on this phone. Needs no account and no server. */
export function FilmHome() {
  const [list, setList] = useState<Film[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [settings, setSettings] = useState(false);
  const [adding, setAdding] = useState(false);
  const busy = useRef(false);

  useOnFocus(
    useCallback(async () => {
      try {
        setList(await films.list());
      } catch {
        setList([]);
        setError('Your videos could not be opened. Close the app and try again.');
      }
    }, []),
  );

  const add = useCallback(async (v: PickedVideo) => {
    const id = await films.add(v).catch(() => {
      throw new Error('That video could not be saved. Check that this phone has enough free space.');
    });
    router.push(`/film/${id}/rim`);
  }, []);

  const pick = async () => {
    if (busy.current) return;
    busy.current = true;
    setError(null);
    setSettings(false);
    setAdding(true);
    try {
      const v = await pickFromLibrary();
      if (v) await add(v);
    } catch (e) {
      setError((e as Error).message);
      setSettings(e instanceof CaptureError && e.openSettings);
    } finally {
      busy.current = false;
      setAdding(false);
    }
  };

  // Android may close the app while the gallery is open. The chosen video is still waiting.
  useEffect(() => {
    void recoverPendingVideo().then(async (found) => {
      const v = found && !busy.current ? takeRecoveredVideo() : null;
      if (v) await add(v).catch((e) => setError((e as Error).message));
    });
  }, [add]);

  return (
    <View testID="film-home">
      <Text style={font.h1} accessibilityRole="header">Your shots</Text>
      <Text style={[font.body, { color: colors.textMuted, marginTop: space.xs, marginBottom: space.lg, lineHeight: 22 }]}>
        {Platform.OS === 'web'
          ? 'Watch a video in slow motion and close on the rim. It stays in this browser until you close the page.'
          : 'Film yourself, then watch it in slow motion and close on the rim. Videos stay on this phone.'}
      </Text>
      <ErrorBanner message={error} testID="film-home-error" />
      {settings ? <Button testID="film-settings" title="Open settings" variant="secondary" onPress={() => void Linking.openSettings()} style={{ marginBottom: space.md }} /> : null}
      <View style={{ gap: space.md }}>
        {Platform.OS !== 'web' ? <Button testID="film-record" title="Record" icon="videocam" disabled={adding} onPress={() => router.push('/film/record')} /> : null}
        <Button testID="film-pick" title={adding ? 'Getting your video' : 'Choose a video'} icon="images" variant={Platform.OS === 'web' ? 'primary' : 'secondary'} loading={adding} onPress={() => void pick()} />
      </View>
      <Text style={[font.small, { marginTop: space.md }]}>For the smoothest slow motion, film in your camera app's slow-motion mode and choose that video here.</Text>

      {list === null ? <Loading /> : null}
      {list?.length === 0 ? (
        <View style={{ marginTop: space.xl }}>
          <SetupTips testID="film-tips" title="Before you film" />
        </View>
      ) : null}
      {list?.length ? (
        <>
          <SectionTitle>Your videos</SectionTitle>
          {list.map((f, i) => (
            <Row key={f.id} f={f} index={i} />
          ))}
        </>
      ) : null}
    </View>
  );
}

function Row({ f, index }: { f: Film; index: number }) {
  const { made, called, waiting } = tally(f.marks);
  const facts = [fmtDuration(f.durationS), f.fps ? `${Math.round(f.fps)} frames a second` : '', size(f.bytes)].filter((x) => x && x !== '–').join(' · ');
  const pic = fit({ w: f.width ?? 16, h: f.height ?? 9 }, { w: 96, h: 72 });
  return (
    <Pressable
      testID={`film-row-${index}`}
      accessibilityRole="button"
      accessibilityLabel={`Video from ${fmtDateTime(f.createdAt)}. ${tallyLine(f.marks)}`}
      onPress={() => router.push(`/film/${f.id}`)}
      style={({ pressed }) => [styles.row, pressed && { backgroundColor: colors.surfaceAlt }]}
    >
      <View style={styles.thumb}>{f.thumb ? <Image source={{ uri: f.thumb }} style={{ width: pic.w, height: pic.h }} /> : <Ionicons name="film-outline" size={24} color={colors.textMuted} />}</View>
      <View style={{ flex: 1 }}>
        <Text style={font.h3}>{fmtDateTime(f.createdAt)}</Text>
        <Text style={font.small}>{facts}</Text>
        {waiting ? <Text style={[font.small, { color: colors.text }]}>{waiting} to call</Text> : null}
      </View>
      {called ? <Text style={styles.tally} maxFontSizeMultiplier={1.3}>{made}/{called}</Text> : null}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 72, marginBottom: 2, backgroundColor: colors.surface, paddingRight: space.lg },
  thumb: { width: 96, height: 72, alignItems: 'center', justifyContent: 'center', backgroundColor: 'black' },
  tally: { fontFamily: display.heavy, fontSize: 28, lineHeight: 32, color: colors.text },
});
