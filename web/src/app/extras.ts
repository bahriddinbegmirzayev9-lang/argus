/**
 * Whether the Learning Center, skills and Creator Mode are there. The server writes it into the page, as `ARGUS_EXTRAS`
 * in `.env` says, and refuses everything that belongs to them if they are not.
 */
export const hasExtras = (): boolean => document.documentElement.dataset.extras === 'on'
