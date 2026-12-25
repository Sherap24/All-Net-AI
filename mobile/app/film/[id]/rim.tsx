import { Redirect, router, useLocalSearchParams } from 'expo-router';
import React from 'react';
import { MarkRim } from '../../../src/components/film/MarkRim';
import { Missing } from '../../../src/components/film/Missing';
import { canRead } from '../../../src/film/reader';
import { useFilm } from '../../../src/components/film/useFilm';

export default function Rim() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { film, missing, error, change } = useFilm(id);
  if (!film) return <Missing gone={missing} />;
  if (film.freed) return <Redirect href={`/film/${id}/recap`} />;
  return <MarkRim film={film} change={change} error={error} onDone={(saved) => router.replace(saved ? (canRead ? `/film/${id}/find` : `/film/${id}?close=1`) : `/film/${id}`)} />;
}
