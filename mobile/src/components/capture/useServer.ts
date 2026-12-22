import { useSyncExternalStore } from 'react';
import { getServer, ServerInfo, subscribeServer } from '../../api/config';

/** The current server; re-renders when it changes. */
export function useServer(): ServerInfo {
  return useSyncExternalStore(subscribeServer, getServer, getServer);
}
