const notice = document.querySelector('.notice');
const panel = document.querySelector('main');
let busy = false;
let invalidated = false;

function clearReviews(message) {
  panel.hidden = true;
  results.replaceChildren();
  tabs.replaceChildren();
  groups = undefined;
  notice.textContent = message;
}

async function refresh(session) {
  if (busy || invalidated || document.hidden) return;
  busy = true;
  try {
    const snapshot = await session.request('/api/signal-reviews', {});
    if (snapshot.lowerGzip && typeof DecompressionStream === 'function') {
      const bytes = Uint8Array.from(atob(snapshot.lowerGzip), ch => ch.charCodeAt(0));
      const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
      snapshot.lower = await new Response(stream).json();
    }
    if (invalidated) return;
    loadSnapshot(snapshot);
    notice.textContent = `Simulated signal results · Updated ${stamp(snapshot.asOf)} UTC · Checks every minute. Prices start at the confirmation close. ${snapshot.lower ? 'Ambiguous candles are checked down to 1m where available.' : 'Finer candles unavailable.'} No trades were placed.`;
    panel.hidden = false;
  } catch {
    clearReviews('Signal reviews unavailable. Retrying automatically. Check your dashboard access if this persists.');
  } finally {
    busy = false;
  }
}

window.createClerkDashboard(window.DASHBOARD_CONFIG, {
  onIdentityChange() {
    invalidated = true;
    clearReviews('Session changed.');
    location.reload();
  },
  onReady(session) {
    if (!session.signedIn()) return clearReviews('Sign in to review signals.');
    notice.textContent = 'Loading signal results…';
    refresh(session);
    setInterval(() => refresh(session), 60000);
    document.addEventListener('visibilitychange', () => refresh(session));
    window.addEventListener('pageshow', event => { if (event.persisted) refresh(session); });
  }
}).catch(() => clearReviews('Sign-in unavailable. Reload to retry.'));
