import { closeModel, openShot } from './balls';
import { callShot, lookArea, lookWindow } from './look';
import { type Mark, setAppCall, toCall } from './model';
import type { Film } from './store';

/**
 * Lets the app call the shots that nobody has looked at. `save` gets the marks after each one, so leaving halfway
 * keeps what is done. If a shot cannot be read, it and the rest are left to the player.
 */
export async function callShots(film: Film, marks: Mark[], save: (marks: Mark[], done: number, of: number) => Promise<boolean>, stopped: () => boolean): Promise<Mark[] | null> {
  const list = marks.filter(toCall);
  if (!film.rim) return marks;
  const area = lookArea(film.rim, (film.width ?? 16) / (film.height ?? 9));
  let failed = false;
  try {
    for (const [i, m] of list.entries()) {
      if (failed) {
        marks = setAppCall(marks, m.id, 'unsure');
        continue;
      }
      try {
        const { from, to } = lookWindow(m.t);
        const shot = await openShot(film.uri, area, from, to);
        try {
          const v = await callShot(shot);
          marks = setAppCall(marks, m.id, v.call ?? 'unsure', v.t);
        } finally {
          shot.close();
        }
      } catch {
        failed = true;
        marks = setAppCall(marks, m.id, 'unsure');
      }
      if (stopped()) return null;
      if (!failed && !(await save(marks, i + 1, list.length))) return null;
    }
    if (failed) await save(marks, list.length, list.length);
    return marks;
  } finally {
    closeModel();
  }
}
