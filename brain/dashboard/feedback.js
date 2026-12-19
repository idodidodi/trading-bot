const byId = id => document.getElementById(id);
function add(parent, tag, text = '') {
  const el = document.createElement(tag);
  el.textContent = text;
  parent.append(el);
  return el;
}

function setup(parent, card, request) {
  const r = card.rating;
  const panel = add(parent, 'article');
  add(panel, 'small', new Date(r.occurred_at).toLocaleString());
  add(panel, 'h3', [r.source, r.timeframe, r.direction, r.strategy].join(' · '));
  add(panel, 'strong', '★'.repeat(r.stars) + '  ' + r.stars + '/5');
  add(panel, 'p', r.reason);
  const note = add(panel, 'input');
  note.placeholder = 'Optional private note';
  note.setAttribute('aria-label', note.placeholder);
  note.maxLength = 500;
  note.value = card.note;
  const actions = add(panel, 'div');
  actions.className = 'actions';
  const status = add(panel, 'output');
  const buttons = ['good', 'bad', 'clear'].map(choice => {
    const button = add(actions, 'button', choice[0].toUpperCase() + choice.slice(1));
    button.className = choice;
    button.onclick = async () => {
      for (const el of [...buttons, note]) el.disabled = true;
      status.textContent = 'Saving…';
      try {
        const saved = await request({action:'vote', display:card.display,
          revision:card.revision, choice, note:note.value});
        Object.assign(card, saved);
        note.value = saved.note;
        refresh();
      } catch {
        status.textContent = 'Could not confirm save. Reload to check your vote.';
      } finally {
        for (const el of [...buttons, note]) el.disabled = false;
      }
    };
    return button;
  });
  function refresh() {
    for (const button of buttons.slice(0,2))
      button.setAttribute('aria-pressed', String(button.className === card.choice));
    status.textContent = ['good','bad'].includes(card.choice) ?
      'Saved · ' + card.choice : 'Unrated';
  }
  note.oninput = () => {status.textContent = 'Choose Good or Bad to save your note.';};
  refresh();
}

function review(parent, report) {
  if (!report) return add(parent, 'p', 'Your first report will appear after the weekly review runs.');
  add(parent, 'p', 'Through Sunday before ' + report.end + ' (UTC). No rules were changed.');
  for (const [version, periods] of Object.entries(report.summary)) {
    add(parent, 'small', version);
    for (const [period, title] of [['week','Last week'],['previous','Previous four weeks']]) {
      const data = periods[period];
      const box = add(parent, 'section');
      add(box, 'h3', title);
      add(box, 'p', data.rated + ' rated · ' + data.skipped + ' skipped · ' +
        data.invalidated + ' invalidated and excluded');
      for (const [stars, b] of Object.entries(data.levels)) {
        const n = b.good + b.bad;
        add(box, 'p', stars + '★ · ' + b.shown + ' setups · ' + b.good + ' Good / ' +
          b.bad + ' Bad' + (n ? ' (' + Math.round(100*b.good/n) + '% Good)' : ''));
      }
      add(box, 'p', data.rho === null ? 'Not enough variation to measure agreement.' :
        'Rank correlation ' + data.rho + ' · ' + (data.rho > 0 ? 'Higher stars received more Good votes.' :
          data.rho < 0 ? 'Lower stars received more Good votes.' : 'No overall trend.'));
      for (const warning of data.warnings) add(box, 'small', warning);
      for (const q of data.questions) {
        const label = [q.side, q.strategy, q.frame, q.trend && q.trend + ' momentum'].filter(Boolean).join(' · ');
        add(box, 'p', q.count + '/' + q.total + ' marked ' + q.choice + ' at ' + q.stars + '★ · ' + label);
        add(box, 'small', q.examples.map(e => e.source + ' ' + new Date(e.at).toLocaleString()).join(' · '));
        if (q.proposed_stars !== null)
          add(box, 'strong', 'Would you consider ' + q.proposed_stars + '★ for these setups? Discuss before changing any rule.');
      }
    }
  }
}

function reset() {
  byId('private').hidden = true;
  byId('cards').replaceChildren();
  byId('review').replaceChildren();
  location.reload();
}
window.addEventListener('pageshow', event => { if (event.persisted) reset(); });
async function start() {
  const session = await window.createClerkDashboard(window.DASHBOARD_CONFIG,
    {onReady() {}, onIdentityChange:reset});
  byId('status').textContent = '';
  if (!session.signedIn()) return;
  const request = body => session.request('/api/brain-feedback', body);
  const data = await request({action:'list'});
  review(byId('review'), data.review);
  for (const card of data.cards) setup(byId('cards'), card, request);
  if (!data.cards.length) add(byId('cards'), 'p', 'No active Brain ratings yet.');
  byId('private').hidden = false;
}
start().catch(() => {byId('status').textContent = 'Review unavailable. Please reload to retry.';});
