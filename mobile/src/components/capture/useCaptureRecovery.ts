import { router } from 'expo-router';
import { useEffect } from 'react';
import { recoverPendingVideo } from '../../lib/pickVideo';

/**
 * If Android closed the app while the camera was open, brings the player back to the record
 * screen with that video. Mount once in a signed-in screen that is there at launch.
 */
export function useCaptureRecovery() {
  useEffect(() => {
    void recoverPendingVideo().then((found) => {
      if (found) router.navigate('/new');
    });
  }, []);
}
