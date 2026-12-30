import { useEvent } from 'expo';
import { useVideoPlayer, type VideoPlayer } from 'expo-video';
import { useCallback, useEffect, useRef, useState } from 'react';
import { describe } from '../../film/describe';
import type { FilmMeta } from '../../film/model';
import { type Film, films } from '../../film/store';
import { useOnFocus } from '../../lib/useOnFocus';

/** Loads one of the player's videos. `missing` when it is not on this phone any more. */
export function useFilm(id: string) {
  const [film, setFilm] = useState<Film | null>(null);
  const [missing, setMissing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const live = useRef(true);
  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
    };
  }, []);
  // Again on coming back: a shot may have been called on another screen.
  const load = useCallback(async () => {
    const f = await films.get(id).catch(() => null);
    if (!live.current) return;
    if (f) setFilm(f);
    else setMissing(true);
  }, [id]);
  useOnFocus(load);
  /** Shows the change at once, then saves it. */
  const change = useCallback(
    async (c: Partial<FilmMeta>) => {
      setFilm((f) => (f ? { ...f, ...c } : f));
      try {
        await films.update(id, c);
        setError(null);
        return true;
      } catch {
        setError('This phone could not save that. Free up some space and try again.');
        return false;
      }
    },
    [id],
  );
  return { film, missing, error, change, reload: load };
}

/** A silent player for the video. The first time it loads, the video's own details are read and kept. */
export function useFilmPlayer(film: Film, change: (c: Partial<FilmMeta>) => Promise<boolean>): { player: VideoPlayer; status: string; /** Its proportions are known, or can't be. */ measured: boolean } {
  const player = useVideoPlayer(film.uri, (p) => {
    p.muted = true;
    p.loop = false;
    p.timeUpdateEventInterval = 0.1;
  });
  const { status } = useEvent(player, 'statusChange', { status: player.status });
  const asked = useRef(false);
  const [gaveUp, setGaveUp] = useState(false);
  const known = film.width !== null && film.thumb !== null;
  useEffect(() => {
    if (status !== 'readyToPlay' || known || asked.current) return;
    asked.current = true;
    describe(film.id, player)
      .then((d) => change(d))
      .catch(() => {
        // The video still plays; it is shown as 16:9 until this works.
        setGaveUp(true);
      });
  }, [status, known, film.id, player, change]);
  return { player, status, measured: film.width !== null || gaveUp };
}
