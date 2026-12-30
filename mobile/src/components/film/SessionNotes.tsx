import React, { useEffect, useRef, useState } from 'react';
import { type FilmMeta, KINDS, MAX_SESSION_NOTE } from '../../film/model';
import { Segmented } from '../Segmented';
import { Field } from '../ui';

const WAIT_MS = 500;

/** What the player was shooting, and anything they want to remember about it. */
export function SessionNotes({ film, change }: { film: FilmMeta; change: (c: Partial<FilmMeta>) => Promise<boolean> }) {
  const [note, setNote] = useState(film.note);
  // Saved a moment after the last letter, and at once when leaving.
  const waiting = useRef<{ note: string; timer: ReturnType<typeof setTimeout> } | null>(null);
  const save = useRef(change);
  save.current = change;
  const flush = () => {
    const w = waiting.current;
    if (!w) return;
    clearTimeout(w.timer);
    waiting.current = null;
    void save.current({ note: w.note.trim() });
  };
  useEffect(() => flush, []);
  const type = (v: string) => {
    setNote(v);
    if (waiting.current) clearTimeout(waiting.current.timer);
    waiting.current = { note: v, timer: setTimeout(flush, WAIT_MS) };
  };
  return (
    <>
      <Segmented testID="recap-kind" label="What were you shooting?" options={KINDS} value={film.kind} onChange={(kind) => void change({ kind })} />
      <Field testID="recap-note" label="Note to yourself" placeholder="New shoes, tired legs, left hand only" maxLength={MAX_SESSION_NOTE} value={note} onChangeText={type} onBlur={flush} />
    </>
  );
}
