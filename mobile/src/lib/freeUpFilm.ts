import { fmtBytes } from './format';
import { type Film, films } from '../film/store';
import { tally } from '../film/model';
import { confirmAsync, notify } from './dialogs';

/** Asks first, then deletes the video of a session and keeps its results. False if nothing changed. */
export async function freeUpFilm(film: Film): Promise<boolean> {
  const { waiting } = tally(film.marks);
  const open = waiting ? ` ${waiting} ${waiting === 1 ? 'shot has' : 'shots have'} no call yet, and you will not be able to call ${waiting === 1 ? 'it' : 'them'}.` : '';
  if (!(await confirmAsync(`Free up ${fmtBytes(film.bytes)}?`, `The video is deleted from this app. Its shots and results stay, but you can't watch or change them any more.${open} A copy in your gallery is not touched.`, 'Delete video', true))) return false;
  try {
    await films.dropVideo(film.id);
    return true;
  } catch {
    notify('Not deleted', 'Close the app and try again.');
    return false;
  }
}
