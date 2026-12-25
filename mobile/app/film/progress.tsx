import { router } from 'expo-router';
import React, { useCallback, useState } from 'react';
import { Progress } from '../../src/components/film/Progress';
import { Loading } from '../../src/components/ui';
import { type Film, films } from '../../src/film/store';
import { useOnFocus } from '../../src/lib/useOnFocus';

export default function FilmProgress() {
  const [list, setList] = useState<Film[] | null>(null);
  useOnFocus(useCallback(async () => setList(await films.list().catch(() => [])), []));
  if (!list) return <Loading />;
  return <Progress films={list} onClose={() => (router.canGoBack() ? router.back() : router.replace('/film'))} />;
}
