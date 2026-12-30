import { Redirect, router, useLocalSearchParams } from 'expo-router';
import React from 'react';
import { FindShots } from '../../../src/components/film/FindShots';
import { Missing } from '../../../src/components/film/Missing';
import { useFilm } from '../../../src/components/film/useFilm';

export default function Find() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { film, missing, change } = useFilm(id);
  if (!film) return <Missing gone={missing} />;
  if (film.freed) return <Redirect href={`/film/${id}/recap`} />;
  return <FindShots film={film} change={change} onDone={(to) => router.replace(to === 'review' ? `/film/${id}?close=1&review=1` : to === 'recap' ? `/film/${id}/recap` : `/film/${id}`)} />;
}
