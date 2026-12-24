import { useIsFocused } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import React from 'react';

/** Dark clock and battery while the orange sky is behind them. The rest of the app uses light ones. */
export function SkyStatusBar({ sky = true }: { sky?: boolean }) {
  return useIsFocused() && sky ? <StatusBar style="dark" /> : null;
}
