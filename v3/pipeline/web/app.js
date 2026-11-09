(function () {
  'use strict';
  var $ = function (s) { return document.querySelector(s); };
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  var fresh = function () { return { label: [], agent: [], language: [], status: [], type: [], min: '', strict: false, offset: 0, sel: null }; };
  var state = fresh();
  var LABEL = { pure_agent: 'Pure agent', pure_human: 'Pure human', hybrid: 'Hybrid', automation_nonai: 'Automation (non-AI)', no_commits: 'No commits', deleted: 'Deleted / private' };
  var AGENT = { '(human table)': 'Human table' };
  var timer = null, seq = 0;
  var fmt = function (n) { return Number(n || 0).toLocaleString(); };

  function params() {
    var p = new URLSearchParams();
    p.set('q', $('#q').value.trim());
    var scope = [];
    if ($('#in-repo').checked) scope.push('repo'); if ($('#in-file').checked) scope.push('file'); if ($('#in-desc').checked) scope.push('desc');
    p.set('in', scope.join(','));
    ['label', 'agent', 'language', 'status', 'type'].forEach(function (k) { if (state[k].length) p.set(k, state[k].join('|')); });
    if (state.min) p.set('min', state.min);
    if (state.strict) p.set('strict', '1');
    p.set('sort', $('#f-sort').value); p.set('limit', $('#f-limit').value); p.set('offset', state.offset);
    return p;
  }

  function facet(boxId, key, items, label, finder) {
    var box = $(boxId); box.replaceChildren();
    var needle = finder ? finder.value.trim().toLowerCase() : '';
    items.forEach(function (it) {
      var text = label ? label(it.name) : it.name;
      if (needle && text.toLowerCase().indexOf(needle) < 0) return;
      var row = el('label', 'frow'); var cb = el('input'); cb.type = 'checkbox';
      cb.checked = state[key].indexOf(it.name) >= 0; cb.disabled = !it.n && !cb.checked;
      cb.onchange = function () {
        var i = state[key].indexOf(it.name);
        if (cb.checked && i < 0) state[key].push(it.name); if (!cb.checked && i >= 0) state[key].splice(i, 1);
        state.offset = 0; run();
      };
      row.append(cb, el('span', 't', text), el('span', 'n', fmt(it.n)));
      box.append(row);
    });
    if (!box.children.length) box.append(el('div', 'fnone', 'None in the data'));
  }

  function badge(text, cls) { return el('span', 'badge' + (cls ? ' ' + cls : ''), text); }

  function card(r) {
    var c = el('article', 'card' + (state.sel === r.pr_id ? ' sel' : '')); c.dataset.id = r.pr_id;
    var row = el('div', 'row1'); row.append(el('h3', '', r.repo ? r.repo + ' #' + r.pr_number : 'PR ' + r.pr_id)); c.append(row);
    c.append(el('div', 'desc', r.title || ''));
    var meta = el('div', 'meta');
    var who = r.label === 'pure_agent' ? (AGENT[r.agent] || r.agent || 'Pure agent') : (LABEL[r.label] || r.label);
    meta.append(badge(who, r.label === 'pure_agent' ? 'agent' : r.label === 'pure_human' ? 'human' : ''));
    if (r.label === 'pure_agent' && r.agent) meta.append(badge('Pure agent', 'cat'));
    if (r.language) meta.append(badge(r.language, 'cat'));
    if (r.status === 'ok') { meta.append(badge(r.n_ref + ' refactoring' + (r.n_ref === 1 ? '' : 's'), r.n_ref ? 'good' : '')); meta.append(badge(r.n_commits + ' commit' + (r.n_commits === 1 ? '' : 's'))); }
    else meta.append(badge(r.status, r.status === 'not analysed' ? '' : 'warn'));
    if (r.cotrailer) meta.append(badge('human co-author trailer'));
    c.append(meta);
    if (r.top && r.top.length) c.append(el('div', 'snip', r.top.map(function (t) { return t[0] + (t[1] > 1 ? ' ×' + t[1] : ''); }).join(' · ')));
    c.onclick = function () { select(r.pr_id); };
    return c;
  }

  function header(m) {
    $('#total-main').textContent = fmt(m.total) + ' PRs in v3';
    $('#total-sub').textContent = '';
  }

  function render(d, keepSel) {
    header(d.meta);
    facet('#f-label-list', 'label', d.facets.label, function (n) { return LABEL[n] || n; });
    facet('#f-agent-list', 'agent', d.facets.agent, function (n) { return AGENT[n] || n; });
    facet('#f-language-list', 'language', d.facets.language);
    facet('#f-status-list', 'status', d.facets.status);
    facet('#f-type-list', 'type', d.facets.type, null, $('#find-type'));
    var n = state.label.length + state.agent.length + state.language.length + state.status.length + state.type.length + (state.min ? 1 : 0) + (state.strict ? 1 : 0);
    var sn = $('#side-n'); sn.textContent = n; sn.classList.toggle('on', n > 0);
    var box = $('#results'); box.replaceChildren();
    var head = el('div', 'results-head'); var s = el('span');
    s.append('Showing ', el('strong', '', d.rows.length ? fmt(d.offset + 1) + '–' + fmt(d.offset + d.rows.length) : '0'), ' of ', el('strong', '', fmt(d.total)), ' pull requests'); head.append(s);
    var pg = el('span'); var pv = el('button', 'btn', 'Previous'), nx = el('button', 'btn', 'Next');
    pv.disabled = d.offset === 0; nx.disabled = d.offset + d.rows.length >= d.total;
    pv.onclick = function () { state.offset = Math.max(0, state.offset - d.limit); state.sel = null; run(); }; nx.onclick = function () { state.offset += d.limit; state.sel = null; run(); };
    pg.append(pv, ' ', nx); head.append(pg); box.append(head);
    if (!d.rows.length) { var e = el('div', 'empty'); e.append(el('h3', '', 'No pull requests match'), el('div', '', 'Try fewer filters or a different search.')); box.append(e); $('#preview').replaceChildren(); state.sel = null; return; }
    d.rows.forEach(function (r) { box.append(card(r)); });
    var still = d.rows.some(function (r) { return r.pr_id === state.sel; });
    if (!still) select(d.rows[0].pr_id); else if (!$('#preview').children.length) select(state.sel);
  }

  function run() {
    var my = ++seq;
    fetch('/api/search?' + params().toString()).then(function (r) { return r.json(); }).then(function (d) { if (my === seq) render(d); }).catch(function (e) {
      var box = $('#results'); box.replaceChildren(); var d = el('div', 'empty'); d.append(el('h3', '', 'Could not load results'), el('div', '', String(e))); box.append(d);
    });
  }

  function select(id) {
    state.sel = id;
    document.querySelectorAll('.card.sel').forEach(function (n) { n.classList.remove('sel'); });
    var c = document.querySelector('.card[data-id="' + id + '"]'); if (c) c.classList.add('sel');
    var pv = $('#preview'); pv.replaceChildren(el('div', 'empty', 'Loading…'));
    fetch('/api/pr?id=' + encodeURIComponent(id)).then(function (r) { return r.json(); }).then(function (d) {
      if (state.sel !== id) return;
      pv.replaceChildren();
      var head = el('div', 'pv-head'); head.append(el('h2', '', d.repo ? d.repo + ' #' + d.pr_number : 'PR ' + d.pr_id), el('div', 'repo', d.title || ''));
      var act = el('div', 'actions');
      if (d.pr_url) { var a = el('a', 'btn primary', 'Open on GitHub'); a.href = d.pr_url; a.target = '_blank'; a.rel = 'noopener'; act.append(a); }
      head.append(act);
      var body = el('div', 'pv-body');
      var who = d.label === 'pure_agent' && d.agent ? ' (' + (AGENT[d.agent] || d.agent) + ')' : (d.agent && d.label !== 'pure_agent' ? ' · agent table: ' + (AGENT[d.agent] || d.agent) : '');
      body.append(el('div', 'pvmeta', (LABEL[d.label] || d.label) + who + ' · ' + (d.language || 'language unknown') + ' · ' + (d.state || '') +
        (d.merged_at ? ' · merged ' + String(d.merged_at).slice(0, 10) : d.created_at ? ' · opened ' + String(d.created_at).slice(0, 10) : '')));
      var why = el('div', 'why' + (d.selected ? '' : ' no')); why.append(el('b', '', 'Why ' + (LABEL[d.label] || d.label)), d.why + ' ' + (d.source_text || ''));
      body.append(why);
      if (d.selected) {
        body.append(el('div', 'pvmeta', 'RefactoringMiner run: ' + d.status + ' · ' + d.n_commits + ' commits · ' + d.n_ref + ' refactorings' + (d.message && d.status !== 'ok' ? ' · ' + d.message : '')));
        var tc = el('div', 'tcount'); d.types.forEach(function (t) { tc.append(badge(t[0] + ' ' + t[1], 'cat')); }); body.append(tc);
        if (d.refactorings.length) {
          var t = el('table', 'rlist'); var h = el('tr'); ['Type', 'File', 'Description'].forEach(function (x) { h.append(el('th', '', x)); }); t.append(h);
          d.refactorings.forEach(function (r) {
            var tr = el('tr'); tr.append(el('td', '', r.type), el('td', 'f', (r.right_file || r.left_file || '') + (r.right_line ? ':' + r.right_line : '')), el('td', '', r.description || '')); t.append(tr);
          });
          body.append(t);
          if (d.truncated) body.append(el('div', 'note', 'Showing the first ' + d.refactorings.length + ' refactorings.'));
        } else if (d.status === 'ok') body.append(el('div', 'empty', 'No refactorings were found in this pull request.'));
      } else if (d.note) body.append(el('div', 'empty', d.note));
      pv.append(head, body); pv.scrollTop = 0;
    });
  }

  function table(box, title, cols, rows, totalRow, cap) {
    box.replaceChildren(); if (title) box.append(el('h2', '', title));
    var t = el('table'); var h = el('tr'); cols.forEach(function (x) { h.append(el('th', '', x)); }); t.append(h);
    rows.concat(totalRow ? [totalRow] : []).forEach(function (r, i) {
      var tr = el('tr', totalRow && i === rows.length ? 'tot' : ''); r.forEach(function (x) { tr.append(el('td', '', typeof x === 'number' ? fmt(x) : x)); }); t.append(tr);
    });
    box.append(t); if (cap) box.append(el('div', 'cap', cap));
  }

  function showResults() {
    fetch('/api/results').then(function (r) { return r.json(); }).then(function (d) {
      header(d.meta);
      var cols = ['Agent table'].concat(d.labels.map(function (l) { return LABEL[l]; })).concat(['Total']);
      var sums = d.labels.map(function () { return 0; });
      var rows = d.table.map(function (r) { r.counts.forEach(function (n, i) { sums[i] += n; });
        return [AGENT[r.agent] || r.agent].concat(r.counts).concat([r.counts.reduce(function (a, b) { return a + b; }, 0)]); });
      var all = sums.reduce(function (a, b) { return a + b; }, 0);
      table($('#split'), 'Dataset split (all pull requests)', cols, rows, ['Total'].concat(sums).concat([all]),
        'Pure agent: an AI-agent account opened the PR and made every commit. Pure human: human opener and commits, no AI signature. Hybrid: anything else with human and AI involvement. Automation: non-AI bots such as dependabot.');
      var rc = ['Group', 'In v3', 'Merged', 'Selected', 'Analysed OK', 'Skipped', 'Failed', 'Waiting', 'Refactorings'];
      var rr = d.run.map(function (r) { return [LABEL[r.label], r.total, r.merged, r.selected, r.ok, r.skipped, r.failed, r.waiting, r.refactorings]; });
      table($('#runtab'), 'RefactoringMiner run', rc, rr, null, 'Selected = merged PRs in Java, Kotlin, Python or JavaScript repositories. Skipped = more than 50 commits. Waiting = not run yet.');
    });
  }

  function view() {
    var rv = location.hash === '#results';
    document.body.classList.toggle('rv', rv); $('#view-results').hidden = !rv; $('#view-browse').hidden = rv;
    $('#nav-results').classList.toggle('on', rv); $('#nav-browse').classList.toggle('on', !rv);
    if (rv) showResults(); else run();
  }

  function reset() { state = fresh(); $('#f-strict').checked = false; $('#q').value = '';
    document.querySelectorAll('#f-min button').forEach(function (b) { b.setAttribute('aria-pressed', b.dataset.v === '' ? 'true' : 'false'); }); run(); }

  $('#form').onsubmit = function (e) { e.preventDefault(); state.offset = 0; run(); };
  $('#q').oninput = function () { clearTimeout(timer); timer = setTimeout(function () { state.offset = 0; run(); }, 350); };
  ['#in-repo', '#in-file', '#in-desc', '#f-sort', '#f-limit'].forEach(function (s) { $(s).onchange = function () { state.offset = 0; run(); }; });
  $('#f-strict').onchange = function () { state.strict = this.checked; state.offset = 0; run(); };
  $('#find-type').oninput = function () { run(); };
  $('#f-clear').onclick = reset;
  document.querySelectorAll('#f-min button').forEach(function (b) { b.onclick = function () {
    state.min = b.dataset.v; document.querySelectorAll('#f-min button').forEach(function (x) { x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); }); state.offset = 0; run(); }; });
  $('#side-toggle').onclick = function () { var on = $('#side').classList.toggle('open'); this.setAttribute('aria-expanded', on ? 'true' : 'false'); };
  ['Extract Method', 'Rename Method', 'Move Class', 'Inline Method', 'Extract Variable', 'Pull Up Method'].forEach(function (t) {
    var c = el('button', 'chip', t); c.type = 'button'; c.onclick = function () { $('#q').value = t; state.offset = 0; run(); }; $('#chips').append(c); });
  window.addEventListener('hashchange', view);
  view();
})();
