import { useKeepAwake } from 'expo-keep-awake';
import React, { useEffect, useRef, useState } from 'react';
import { Text } from 'react-native';
import { findShots } from '../../film/findShots';
import type { FilmMeta } from '../../film/model';
import { withFound } from '../../film/scan';
import type { Film } from '../../film/store';
import { colors, font, space } from '../../theme';
import { Button, ProgressBar, Screen } from '../ui';

/** Splits the video into shots, on the phone. The player can always leave and mark them by hand. */
export function FindShots({ film, change, onDone }: { film: Film; change: (c: Partial<FilmMeta>) => Promise<boolean>; onDone: (review: boolean) => void }) {
  useKeepAwake();
  const [at, setAt] = useState({ part: 0, found: 0 });
  const [end, setEnd] = useState<'none' | 'failed' | null>(null);
  const [run, setRun] = useState(0);
  const live = useRef({ film, change, onDone });
  live.current = { film, change, onDone };

  useEffect(() => {
    let stopped = false;
    setEnd(null);
    setAt({ part: 0, found: 0 });
    findShots(live.current.film, (part, found) => !stopped && setAt({ part, found }), () => stopped)
      .then(async (times) => {
        if (!times || stopped) return;
        const marks = withFound(live.current.film.marks, times);
        const saved = await live.current.change({ marks, searched: true });
        if (stopped) return;
        if (!saved) setEnd('failed');
        else if (marks.some((m) => m.call === null)) live.current.onDone(true);
        else setEnd('none');
      })
      .catch(() => !stopped && setEnd('failed'));
    return () => {
      stopped = true;
    };
  }, [run]);

  const title = end === 'none' ? 'No shots found' : end === 'failed' ? 'That did not work' : 'Finding your shots';
  const text =
    end === 'none'
      ? 'We look for a ball reaching the rim. Check that the ring sits on the rim, or watch the video and tap when a shot lands.'
      : end === 'failed'
        ? 'This phone could not go through the video. You can still watch it and tap when a shot lands.'
        : 'We look for each time a ball reaches the rim. You decide what went in. Keep the app open.';
  return (
    <Screen testID="screen-film-find" edges={['top', 'bottom']} contentStyle={{ paddingTop: space.xxl * 2 }}>
      <Text style={font.h1} accessibilityRole="header">{title}</Text>
      <Text style={[font.body, { color: colors.textMuted, lineHeight: 22, marginTop: space.sm, marginBottom: space.xl }]}>{text}</Text>
      {end === null ? (
        <>
          <ProgressBar value={at.part} testID="find-progress" />
          <Text style={[font.h3, { marginTop: space.md, marginBottom: space.xl }]} testID="find-count">
            {at.found === 0 ? 'None yet' : `${at.found} ${at.found === 1 ? 'shot' : 'shots'} so far`}
          </Text>
        </>
      ) : end === 'failed' ? (
        <Button testID="find-retry" title="Try again" onPress={() => setRun((n) => n + 1)} />
      ) : null}
      <Button testID="find-skip" title="Watch the whole video" variant={end === 'none' ? 'primary' : 'ghost'} onPress={() => onDone(false)} />
    </Screen>
  );
}
