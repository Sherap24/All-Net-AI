import { router } from 'expo-router';
import React from 'react';
import { Recorder } from '../../src/components/film/Recorder';

export default function Record() {
  return <Recorder onDone={(id) => router.replace(`/film/${id}/rim`)} onClose={() => (router.canGoBack() ? router.back() : router.replace('/film'))} />;
}
