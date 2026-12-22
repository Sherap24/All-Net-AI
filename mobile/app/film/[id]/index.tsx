import { router, useLocalSearchParams } from 'expo-router';
import React from 'react';
import { Missing } from '../../../src/components/film/Missing';
import { useFilm } from '../../../src/components/film/useFilm';
import { Watch } from '../../../src/components/film/Watch';
import { films } from '../../../src/film/store';
import { confirmAsync, notify } from '../../../src/lib/dialogs';

export default function WatchFilm() {
  const { id, close } = useLocalSearchParams<{ id: string; close?: string }>();
  const { film, missing, error, change } = useFilm(id);
  const back = () => (router.canGoBack() ? router.back() : router.replace('/film'));
  const remove = async () => {
    if (!(await confirmAsync('Delete this video?', 'The video and the shots you marked are removed from this app. A copy in your gallery is not touched.', 'Delete', true))) return;
    try {
      await films.remove(id);
      back();
    } catch {
      notify('Not deleted', 'Close the app and try again.');
    }
  };
  if (!film) return <Missing gone={missing} />;
  return <Watch film={film} change={change} error={error} startClose={close === '1'} onBack={back} onMarkRim={() => router.replace(`/film/${id}/rim`)} onDelete={() => void remove()} />;
}
