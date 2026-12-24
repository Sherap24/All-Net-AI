import { router } from 'expo-router';
import React from 'react';
import { FilmHome } from '../../src/components/film/FilmHome';

export default function Films() {
  return <FilmHome onClose={() => (router.canGoBack() ? router.back() : router.replace('/'))} />;
}
