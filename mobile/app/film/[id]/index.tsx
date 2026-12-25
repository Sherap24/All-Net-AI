import { Redirect, router, useLocalSearchParams } from 'expo-router';
import React from 'react';
import { Missing } from '../../../src/components/film/Missing';
import { useFilm } from '../../../src/components/film/useFilm';
import { Watch } from '../../../src/components/film/Watch';
import { canRead } from '../../../src/film/reader';
import { removeFilm } from '../../../src/lib/removeFilm';

/** `review`: start calling. `shot`: open that shot. `only`: stay with the makes or the misses. */
export default function WatchFilm() {
  const { id, close, review, shot, only } = useLocalSearchParams<{ id: string; close?: string; review?: string; shot?: string; only?: string }>();
  const { film, missing, error, change } = useFilm(id);
  const back = () => (router.canGoBack() ? router.back() : router.replace('/film'));
  if (!film) return <Missing gone={missing} />;
  if (film.freed) return <Redirect href={`/film/${id}/recap`} />;
  return (
    <Watch
      film={film}
      change={change}
      error={error}
      startClose={close === '1'}
      startReview={review === '1'}
      startShot={shot ? Number(shot) : null}
      only={only === 'made' || only === 'missed' ? only : null}
      onFind={canRead ? () => router.replace(`/film/${id}/find`) : null}
      onBack={back}
      onMarkRim={() => router.replace(`/film/${id}/rim`)}
      // Goes back to the recap this came from, or puts it in this screen's place.
      onRecap={() => router.dismissTo(`/film/${id}/recap`)}
      onDelete={() => void removeFilm(id).then((gone) => gone && router.dismissTo('/film'))}
    />
  );
}
