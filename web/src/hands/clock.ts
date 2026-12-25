/** Keeps time for a page that nobody sees. Browsers slow down its own clocks, but not those of its workers. */
const scope = self as unknown as { postMessage: (tick: null) => void }
setInterval(() => scope.postMessage(null), 33)
