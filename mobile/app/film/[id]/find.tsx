import { router, useLocalSearchParams } from 'expo-router';
import React from 'react';
import { FindShots } from '../../../src/components/film/FindShots';
import { Missing } from '../../../src/components/film/Missing';
import { useFilm } from '../../../src/components/film/useFilm';

export default function Find() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { film, missing, change } = useFilm(id);
  if (!film) return <Missing gone={missing} />;
  return <FindShots film={film} change={change} onDone={(review) => router.replace(review ? `/film/${id}?close=1&review=1` : `/film/${id}`)} />;
}
