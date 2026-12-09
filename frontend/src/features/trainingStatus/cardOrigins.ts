// A key once shipped is never renamed nor reused for another block, or the order kept on the
// devices is read wrong.
/** The blocks of each training status screen, in the order the code lays them out. */
export const CARD_ORIGINS = {
  overview: ['today', 'hrMax', 'intensity', 'predictions', 'loadChart'],
  week: ['figures', 'review', 'days', 'load'],
  load: ['tiles', 'spikes', 'chart', 'intensity', 'recent'],
  predictions: ['goal', 'races', 'history', 'competitions', 'keySessions'],
  fitness: ['thresholds', 'thresholdsChart', 'index', 'recovery'],
} as const satisfies Record<string, readonly string[]>

/** A training status screen whose cards can be reordered. */
export type CardScreen = keyof typeof CARD_ORIGINS
