import React from 'react';
import type { FinalOutcome, SessionStatus } from '../api/types';
import { colors } from '../theme';
import { Chip } from './ui';

export function OutcomeChip({ outcome, testID }: { outcome: FinalOutcome; testID?: string }) {
  switch (outcome) {
    case 'made':
      return <Chip text="Made" color={colors.made} bg={colors.madeDim} icon="checkmark-circle" testID={testID} />;
    case 'missed':
      return <Chip text="Missed" color={colors.missed} bg={colors.missedDim} icon="close-circle" testID={testID} />;
    case 'not_a_shot':
      return <Chip text="Not a shot" color={colors.textFaint} bg={colors.surfaceAlt} icon="remove-circle" testID={testID} />;
    default:
      return <Chip text="Uncertain" color={colors.uncertain} bg={colors.uncertainDim} icon="help-circle" testID={testID} />;
  }
}

export function StatusChip({ status, progress, testID }: { status: SessionStatus; progress: number | null; testID?: string }) {
  switch (status) {
    case 'done':
      return null;
    case 'failed':
      return <Chip text="Failed" color={colors.missed} bg={colors.missedDim} icon="warning" testID={testID} />;
    case 'uploaded':
      return <Chip text="Preparing preview" color={colors.warn} bg={colors.warnDim} icon="hourglass" testID={testID} />;
    case 'preview_ready':
      return <Chip text="Confirm hoop" color={colors.accent} bg={colors.accentDim} icon="basketball" testID={testID} />;
    case 'queued':
      return <Chip text="Queued" color={colors.warn} bg={colors.warnDim} icon="time" testID={testID} />;
    case 'processing':
      return (
        <Chip
          text={`Processing ${Math.round((progress ?? 0) * 100)}%`}
          color={colors.warn}
          bg={colors.warnDim}
          icon="sync"
          testID={testID}
        />
      );
  }
}
