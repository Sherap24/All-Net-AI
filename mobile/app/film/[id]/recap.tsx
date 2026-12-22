import { router, useLocalSearchParams } from 'expo-router';
import React from 'react';
import { FilmRecap } from '../../../src/components/film/FilmRecap';
import { Missing } from '../../../src/components/film/Missing';
import { useFilm } from '../../../src/components/film/useFilm';
import { removeFilm } from '../../../src/lib/removeFilm';

export default function Recap() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { film, missing } = useFilm(id);
  if (!film) return <Missing gone={missing} />;
  const close = () => router.dismissTo('/film');
  return <FilmRecap film={film} onClose={close} onDelete={() => void removeFilm(id).then((gone) => gone && close())} />;
}
