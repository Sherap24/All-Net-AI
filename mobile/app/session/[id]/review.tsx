import { router, useLocalSearchParams } from 'expo-router';
import React, { useMemo } from 'react';
import { api, track } from '../../../src/api/client';
import { resolveMediaUrl } from '../../../src/api/config';
import { FilmReview, type ReviewSource } from '../../../src/components/review/FilmReview';
import { friendlyReason } from '../../../src/lib/shots';

/**
 * Quick review: one uncertain shot at a time. Every answer is saved to the server before the
 * next shot appears, so leaving halfway loses nothing.
 */
export default function QuickReview() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const source = useMemo<ReviewSource>(() => {
    let locked = false;
    return {
      portrait: false,
      load: async () => {
        const s = await api.session(id);
        locked = (s.locked_features || []).includes('shot_clips');
        return s;
      },
      save: async (shotId, label) => {
        if (label == null) await api.undoCorrection(id, shotId);
        else {
          await api.correct(id, shotId, label);
          track('shot_corrected', { session_id: id, shot_id: shotId, label, via: 'quick_review' });
        }
      },
      media: (shot) => {
        const thumb = resolveMediaUrl(shot.thumbnail_url);
        return { clip: locked ? null : resolveMediaUrl(shot.clip_url), thumb: thumb ? { uri: thumb } : null };
      },
      why: (shot) => (shot.outcome === 'uncertain' ? friendlyReason(shot.reason) : null),
    };
  }, [id]);

  return (
    <FilmReview
      source={source}
      onDone={(finished) => router.dismissTo(finished ? `/session/${id}?done=1` : `/session/${id}`)}
    />
  );
}
