import { films } from '../film/store';
import { confirmAsync, notify } from './dialogs';

/** Asks first, then deletes one of the player's own videos. False if it is still there. */
export async function removeFilm(id: string): Promise<boolean> {
  if (!(await confirmAsync('Delete this video?', 'The video and the shots you marked are removed from this app. A copy in your gallery is not touched.', 'Delete', true))) return false;
  try {
    await films.remove(id);
    return true;
  } catch {
    notify('Not deleted', 'Close the app and try again.');
    return false;
  }
}
