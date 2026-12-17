import type deCommon from '../de/common';

// Shared texts for all areas.
const en: Record<keyof typeof deCommon, string> = {
  'common.save': 'Save',
  'common.cancel': 'Cancel',
  'common.close': 'Close',
  'common.delete': 'Delete',
  'common.edit': 'Edit',
  'common.back': 'Back',
  'common.next': 'Next',
  'common.confirm': 'Confirm',
  'common.search': 'Search',
  'common.retry': 'Try again',
  'common.loading': 'Loading…',
  'common.error': 'Error',
  'common.yes': 'Yes',
  'common.no': 'No',
  'common.language': 'Language',
  'common.skip': 'Skip',
  'common.refresh': 'Refresh',
  'common.err.transcription': 'Transcription failed',
  'common.err.audioLoad': 'Failed to load audio',
  'common.err.speech': 'Speech synthesis failed',
  'common.err.memoryStart': 'This memory could not be started.',
  'common.err.download': 'The download could not be started. Please try again.',
  'common.err.copyTitle': 'Copy',
  'common.lang.onRequest': 'on request',
  'common.lang.requested': 'Request saved. The language pack will be provided once the box is online.',
  'common.lang.queued': 'requested',
};
export default en;
