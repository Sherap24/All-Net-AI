import type { ReviewSource } from '../components/review/FilmReview';
import { sample } from './store';
import { SAMPLE_RIM, sampleMedia } from './media';

export const sampleSource: ReviewSource = {
  load: sample.load,
  save: async (shotId, label) => {
    try {
      await sample.call(shotId, label);
    } catch {
      throw new Error('This phone could not store it. Free up some space and try again.');
    }
  },
  media: (shot) => sampleMedia(shot.shot_id),
  rim: SAMPLE_RIM,
  portrait: true,
  tag: 'Simulated',
};
