import { router, useLocalSearchParams } from 'expo-router';
import React from 'react';
import { FilmReview } from '../../src/components/review/FilmReview';
import { sampleSource } from '../../src/sample/source';

export default function SampleReview() {
  const { shot } = useLocalSearchParams<{ shot?: string }>();
  const only = shot && Number.isInteger(Number(shot)) ? Number(shot) : undefined;
  return (
    <FilmReview
      source={sampleSource}
      only={only}
      onDone={(finished) => router.dismissTo(finished && only == null ? '/sample/recap?done=1' : '/sample/recap')}
    />
  );
}
