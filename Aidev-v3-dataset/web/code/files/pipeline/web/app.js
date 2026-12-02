(function () {
  'use strict';
  var $ = function (s) { return document.querySelector(s); };
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  var fresh = function () { return { label: [], agent: [], language: [], status: [], type: [], min: '', offset: 0, sel: null }; };
  var state = fresh();
  var LABEL = { pure_agent: 'Agent', pure_human: 'Human', hybrid: 'Hybrid', unclassified: 'Unclassified' };
  var AGENT = { '(human table)': 'Human table' };
  var timer = null, seq = 0;
  var STATUS = { 'ok': 'Analysed', 'not analysed': 'Not selected', 'partial': 'Partial', 'timeout': 'Pending (timeout)', 'error': 'Error', 'skipped': 'Pending (skipped)' };
  var fmt = function (n) { return Number(n || 0).toLocaleString('en-US'); };

  function params() {
    var p = new URLSearchParams();
    p.set('q', $('#q').value.trim());
    var scope = [];
    if ($('#in-repo').checked) scope.push('repo'); if ($('#in-file').checked) scope.push('file'); if ($('#in-desc').checked) scope.push('desc');
    p.set('in', scope.join(','));
    ['label', 'agent', 'language', 'status', 'type'].forEach(function (k) { if (state[k].length) p.set(k, state[k].join('|')); });
    if (state.min) p.set('min', state.min);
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
    var who = r.label === 'pure_agent' ? (AGENT[r.agent] || r.agent || 'Agent') : (LABEL[r.label] || r.label);
    meta.append(badge(who, r.label === 'pure_agent' ? 'agent' : r.label === 'pure_human' ? 'human' : ''));
    if (r.language) meta.append(badge(r.language, 'cat'));
    if (r.status === 'ok') { meta.append(badge(r.n_ref + ' refactoring' + (r.n_ref === 1 ? '' : 's'), r.n_ref ? 'good' : '')); meta.append(badge(r.n_commits + ' commit' + (r.n_commits === 1 ? '' : 's'))); }
    else meta.append(badge(STATUS[r.status] || r.status, r.status === 'not analysed' ? '' : 'warn'));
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
    facet('#f-status-list', 'status', d.facets.status, function (n) { return STATUS[n] || n; });
    facet('#f-type-list', 'type', d.facets.type, null, $('#find-type'));
    var n = state.label.length + state.agent.length + state.language.length + state.status.length + state.type.length + (state.min ? 1 : 0);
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

  function bars(rows, opt) {            // rows: [{label, a, b, note}] horizontal paired bars
    var box = el('div', 'bars'), max = opt.max || 100;
    rows.forEach(function (r) {
      var row = el('div', 'brow'); row.append(el('div', 'bl', r.label));
      var col = el('div', 'bcol');
      [['a', r.a], ['h', r.b]].forEach(function (x) {
        if (x[1] === null || x[1] === undefined) return;
        var line = el('div', 'bline'), track = el('div', 'btrack'), fill = el('div', 'bfill ' + x[0]);
        fill.style.width = Math.max(x[1] / max * 100, 0.8) + '%'; track.append(fill);
        line.append(track, el('span', 'bv', opt.fmt(x[1]))); col.append(line);
      });
      row.append(col); if (r.note) row.append(el('div', 'bn', r.note)); box.append(row);
    });
    return box;
  }
  function dashCard(title, sub) { var c = el('section', 'dcard'); c.append(el('h3', '', title)); if (sub) c.append(el('p', 'dsub', sub)); return c; }
  function legendKey() { var k = el('div', 'chkey'); k.append(el('span', 'k a', 'Agent'), el('span', 'k h', 'Human')); return k; }

  var dashLoaded = false, stLoaded = false, STATS = null;
  function getStats() { return STATS ? Promise.resolve(STATS) : fetch('/api/stats').then(function (r) { return r.json(); }).then(function (d) { STATS = d; return d; }); }

  function showResults() {
    if (dashLoaded) return;
    getStats().then(function (d) {
      var x = d.dash, box = $('#dash'); box.replaceChildren();
      if (!x || x.error || !x.split) { box.append(el('div', 'empty', 'No statistics found yet. Put stats.json in the data folder.')); return; }
      dashLoaded = true; $('#total-main').textContent = fmt(x.total.prs) + ' PRs in v3'; $('#total-sub').textContent = fmt(x.total.repos) + ' repositories';
      var agent = x.split.filter(function (r) { return r.name === 'Agent'; })[0], human = x.split.filter(function (r) { return r.name === 'Human'; })[0];
      var kp = el('div', 'kpis');
      [['Pull requests in v3', fmt(x.total.prs), fmt(x.total.repos) + ' repositories'], ['Agent', fmt(agent.n), fmt(agent.repos) + ' repositories'],
       ['Human', fmt(human.n), fmt(human.repos) + ' repositories'], ['Selected for RefactoringMiner', fmt(x.selected.prs), fmt(x.selected.repos) + ' repositories'],
       ['Analysed', fmt(x.analysed.agent + x.analysed.human), fmt(x.analysed.agent) + ' agent · ' + fmt(x.analysed.human) + ' human']].forEach(function (k) {
        var c = el('div', 'kpi'); c.append(el('div', 'kl', k[0]), el('div', 'kv', k[1]), el('div', 'ks', k[2])); kp.append(c); });
      box.append(kp);
      var grid = el('div', 'dgrid');
      var c1 = dashCard('Who wrote the pull requests', 'All ' + fmt(x.total.prs) + ' PRs, by commit author');
      var mx = Math.max.apply(null, x.split.map(function (r) { return r.n; }));
      var sp = el('div', 'bars');
      x.split.forEach(function (r) { var row = el('div', 'brow wide'); row.append(el('div', 'bl', r.name));
        var line = el('div', 'bline'), tr = el('div', 'btrack'), f = el('div', 'bfill n'); f.style.width = Math.max(r.n / mx * 100, 0.8) + '%'; tr.append(f);
        line.append(tr, el('span', 'bv', fmt(r.n) + ' · ' + r.pct + '%')); row.append(line); sp.append(row); });
      c1.append(sp); grid.append(c1);
      var c2 = dashCard('From selection to analysis', 'PRs selected for RefactoringMiner and how many were analysed');
      [['Agent', x.funnel.agent], ['Human', x.funnel.human]].forEach(function (f) {
        var tot = f[1].selected, row = el('div', 'fun'); row.append(el('div', 'bl', f[0] + ' · ' + fmt(tot) + ' selected'));
        var track = el('div', 'ftrack'), ok = el('div', 'fok'), miss = el('div', 'fmiss');
        ok.style.width = (100 * f[1].analysed / tot) + '%'; miss.style.width = (100 * f[1].missed / tot) + '%'; track.append(ok, miss);
        row.append(track, el('div', 'bn', fmt(f[1].analysed) + ' analysed · ' + fmt(f[1].missed) + ' without results (errors or still pending)')); c2.append(row); });
      grid.append(c2);
      var c3 = dashCard('From analysis to the research questions', 'RQ1 to RQ3 use the analysed PRs in which RefactoringMiner found at least one refactoring; RQ4 uses the merged PRs of that set');
      [['Agent', x.analysed.agent, 10207, 6188], ['Human', x.analysed.human, 1141, 919]].forEach(function (f) {
        var row = el('div', 'fun'); row.append(el('div', 'bl', f[0] + ' · ' + fmt(f[1]) + ' analysed'));
        var track = el('div', 'ftrack'), ok = el('div', 'fok'), miss = el('div', 'fmiss');
        ok.style.width = (100 * f[2] / f[1]) + '%'; miss.style.width = (100 - 100 * f[2] / f[1]) + '%'; track.append(ok, miss);
        row.append(track, el('div', 'bn', fmt(f[2]) + ' with at least one refactoring (RQ1 to RQ3) · ' + fmt(f[3]) + ' of them merged (RQ4)')); c3.append(row); });
      grid.append(c3); box.append(grid);
      var go = el('a', 'btn primary gobtn', 'See all 13 tables →'); go.href = '#stats'; box.append(go);
    });
  }

  // Tables 10-12 hold 7 languages x top 10: show one language at a time (first language by default) instead of the whole long table.
  function langTable(c, t) {
    var langs = []; t.rows.forEach(function (r) { if (r[0] !== 'All languages' && langs.indexOf(r[0]) < 0) langs.push(r[0]); });
    var bar = el('div', 'langbar'), lab = el('label', 'langlbl', 'Language'), sel = el('select', 'langsel'); sel.setAttribute('aria-label', 'Language for Table ' + t.n);
    langs.forEach(function (l) { var o = el('option', '', l); o.value = l; sel.append(o); }); lab.append(sel); bar.append(lab);
    var info = el('div', 'langinfo'), wrap = el('div', 'twrap'); c.append(bar, info, wrap);
    function draw() {
      var rows = t.rows.filter(function (r) { return r[0] === sel.value; }); info.replaceChildren(); wrap.replaceChildren(); if (!rows.length) return;
      [['Total PRs', rows[0][1]], ['Total commits', rows[0][2]]].forEach(function (k) { var b = el('span', 'lchip'); b.append(el('span', 'lk', k[0]), el('b', '', k[1])); info.append(b); });
      var tb = el('table', 'ttab'), hr = el('tr');
      ['#', 'Refactoring type', 'Count', '% of refactorings'].forEach(function (x, i) { hr.append(el('th', i > 1 ? 'num' : '', x)); }); tb.append(hr);
      rows.forEach(function (r) { var tr = el('tr'); [r[3], r[4], r[5], r[6]].forEach(function (v, j) { tr.append(el('td', j > 1 ? 'num' : '', v)); }); tb.append(tr); });
      wrap.append(tb);
    }
    sel.onchange = draw; draw();
  }

  function showStats() {
    if (stLoaded) return;
    getStats().then(function (d) {
      if (!d.tables || !d.tables.length) { $('#sttables').replaceChildren(el('div', 'empty', 'No statistics found yet. Put stats.json in the data folder.')); return; }
      stLoaded = true;
      var jump = $('#stjump'), box = $('#sttables'); jump.replaceChildren(); box.replaceChildren();
      var byN = {}; d.tables.forEach(function (t) { byN[t.n] = t; });
      d.sections.forEach(function (sec) {
        var head = el('div', 'sechead'); head.id = 'sec' + sec.id; head.append(el('span', 'secid', sec.id), el('h2', '', sec.title)); box.append(head);
        sec.tables.forEach(function (n) {
          var t = byN[n]; if (!t) return;
          var a = el('a', '', 'Table ' + n); a.href = '#stats'; a.onclick = function (e) { e.preventDefault(); document.getElementById('st' + n).scrollIntoView({ behavior: 'smooth', block: 'start' }); }; jump.append(a);
          var c = el('section', 'tcard'); c.id = 'st' + n;
          var h = el('div', 'thead'); h.append(el('span', 'tnum', 'Table ' + n), el('h3', '', t.title)); c.append(h);
          if ((n === 10 || n === 11 || n === 12) && t.cols[0] === 'Language') { langTable(c, t); if (t.note) c.append(el('p', 'tnote', t.note)); box.append(c); return; }
          var wrap = el('div', 'twrap'), tb = el('table', 'ttab'), hr = el('tr');
          t.cols.forEach(function (x, i) { hr.append(el('th', (i && x.indexOf('Source') !== 0) ? 'num' : '', x)); }); tb.append(hr);
          t.rows.forEach(function (r, i) {
            var cls = (t.bold.indexOf(i) >= 0 ? 'tot' : '') + ((t.subs || []).indexOf(i) >= 0 ? ' sub' : ''), tr = el('tr', cls.trim());
            r.forEach(function (v, j) { var s = v === null || v === undefined ? '–' : typeof v === 'number' ? fmt(v) : v; tr.append(el('td', (j && t.cols[j].indexOf('Source') !== 0) ? 'num' : '', s)); }); tb.append(tr); });
          wrap.append(tb); c.append(wrap); if (t.note) c.append(el('p', 'tnote', t.note)); box.append(c);
        });
      });
    });
  }


  // ---------------------------------------------------------------- RQ1: keyword search over title and description
  var rq1Loaded = false;
  function size(n) { return n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : n >= 1024 ? Math.round(n / 1024) + ' KB' : n + ' bytes'; }
  function showRq1() {
    if (rq1Loaded) return;
    var box = $('#stats-rq1');
    fetch('/api/rq1').then(function (r) { return r.json(); }).then(function (d) {
      box.replaceChildren();
      if (!d.available) { box.append(el('div', 'empty', 'The RQ1 files were not found. Put the RQ1 folder in Aidev-v3-dataset on the server.')); return; }
      rq1Loaded = true;
      var hero = el('section', 'hero'); hero.append(el('h1', '', 'RQ1: refactoring documentation'),
        el('p', '', 'How do the refactoring documentation patterns of AI coding agents differ from those of humans in terms of density, diversity and focus? Here: how often the refactoring keywords appear in the title and the description of the pull requests.')); box.append(hero);

      var S = {}; d.summary.forEach(function (r) { S[r.label + '|' + r.field] = r; });
      var A = function (f, all) { return S['pure_agent' + (all ? '' : ' (non-empty description only)') + '|' + f]; };
      var H = function (f, all) { return S['pure_human' + (all ? '' : ' (non-empty description only)') + '|' + f]; };
      var FIELDS = [['title', 'Title'], ['description', 'Description'], ['both', 'Title and description']];

      var how = dashCard('How the search works');
      var ul = el('ul', 'howlist');
      ['Population: the Agent and Human PRs that RefactoringMiner analysed and in which it found at least one refactoring (' + fmt(A('both', true).PRs) + ' Agent, ' + fmt(H('both', true).PRs) + ' Human). Each PR appears once.',
       'Text: the title and the description of each PR, taken from the AIDev dataset. Titles or descriptions that were empty in the dataset were looked up on GitHub; PRs that still have no description are searched by title only.',
       'Keywords: the 546 unique entries of the SAR keyword list. A keyword matches where a word starts with it (so “renam” finds renamed and renaming); phrases match as written; case is ignored.',
       'Counts: a PR counts once per keyword and field, however often the word appears in it.'].forEach(function (t) { ul.append(el('li', '', t)); });
      how.append(ul); box.append(how);

      var kp = el('div', 'kpis');
      [['Agent PRs searched', fmt(A('both', true).PRs), 'title and description'], ['Human PRs searched', fmt(H('both', true).PRs), 'title and description'],
       ['Agent PRs with a keyword', A('both', true).pct_with_match + '%', fmt(A('both', true).PRs_with_match) + ' of ' + fmt(A('both', true).PRs)],
       ['Human PRs with a keyword', H('both', true).pct_with_match + '%', fmt(H('both', true).PRs_with_match) + ' of ' + fmt(H('both', true).PRs)]].forEach(function (k) {
        var c = el('div', 'kpi'); c.append(el('div', 'kl', k[0]), el('div', 'kv', k[1]), el('div', 'ks', k[2])); kp.append(c); });
      box.append(kp);

      var c1 = dashCard('PRs with at least one keyword', 'Share of the PRs of each group, by where the keyword appears');
      c1.append(legendKey());
      c1.append(bars(FIELDS.map(function (f) { return { label: f[1], a: Number(A(f[0], true).pct_with_match), b: Number(H(f[0], true).pct_with_match) }; }),
                     { max: 100, fmt: function (v) { return v.toFixed(1) + '%'; } }));
      box.append(c1);

      function avgTable(title, sub, all) {
        var c = dashCard(title, sub), wrap = el('div', 'twrap'), tb = el('table', 'ttab'), hr = el('tr');
        ['Where', 'Agent PRs', 'Human PRs', 'Agent: distinct keywords per PR', 'Human: distinct keywords per PR', 'Agent: matches per PR', 'Human: matches per PR'].forEach(function (x, i) { hr.append(el('th', i ? 'num' : '', x)); }); tb.append(hr);
        FIELDS.forEach(function (f) {
          var a = A(f[0], all), h = H(f[0], all), tr = el('tr');
          [f[1], fmt(a.PRs), fmt(h.PRs), a.avg_distinct_keywords, h.avg_distinct_keywords, a.avg_total_matches, h.avg_total_matches].forEach(function (v, j) { tr.append(el('td', j ? 'num' : '', String(v))); }); tb.append(tr); });
        wrap.append(tb); c.append(wrap); return c;
      }
      box.append(avgTable('Keywords per PR', 'Average number of different keywords and of matches in a PR', true));
      if (A('description', false)) box.append(avgTable('Only PRs that have a description', 'The same, leaving out the PRs whose description is empty (' + fmt(H('both', true).PRs - H('description', false).PRs) + ' Human, ' + fmt(A('both', true).PRs - A('description', false).PRs) + ' Agent)', false));

      var c3 = dashCard('Keywords in the PRs', 'Each word with the number of PRs that contain it. Most frequent first, five per row.');
      var open = el('a', 'btn', 'Open this table as a web page'); open.href = '/rq1/rq1_keyword_table.html?view=1'; open.target = '_blank'; open.rel = 'noopener'; c3.append(open);
      var wrap = el('div', 'twrap'), tb = el('table', 'ttab kwtab'), hh = el('tr');
      var th1 = el('th', '', 'Human PRs'); th1.colSpan = 5; var th2 = el('th', 'kwd', 'Agent PRs'); th2.colSpan = 5; hh.append(th1, th2); tb.append(hh);
      var last = '';
      d.grid.forEach(function (r) {
        if (r[0] !== last) { last = r[0]; var sr = el('tr', 'sub'); var a = el('td', '', r[0]); a.colSpan = 5; var b = el('td', 'kwd', r[0]); b.colSpan = 5; sr.append(a, b); tb.append(sr); }
        var tr = el('tr'); r.slice(1).forEach(function (v, j) {
          var td = el('td', j === 5 ? 'kwd' : '');
          var m = /^(.*) \((\d+)\)$/.exec(v || ''); if (m) { td.append(el('b', '', m[1]), ' ', el('span', 'kwn', fmt(m[2]))); }
          tr.append(td); });
        tb.append(tr); });
      wrap.append(tb); c3.append(wrap); box.append(c3);

      var c4 = dashCard('Download the script and the results', 'The script that did all of this and every file it wrote');
      var all = el('a', 'btn primary', 'Download everything (zip)'); all.href = '/rq1.zip'; c4.append(all);
      var list = el('div', 'dllist');
      d.files.forEach(function (f) {
        var row = el('div', 'dlrow'), info = el('div', 'dlinfo');
        var nm = el('div', 'dlname'); nm.append(el('span', 'dlkind ' + f.kind.toLowerCase(), f.kind), ' ', el('code', '', f.name)); info.append(nm, el('div', 'dldesc', f.desc));
        var right = el('div', 'dlright'); right.append(el('span', 'dlsize', size(f.size)));
        var a = el('a', 'btn', 'Download'); a.href = '/rq1/' + encodeURIComponent(f.name); a.setAttribute('download', f.name); right.append(a);
        row.append(info, right); list.append(row); });
      c4.append(list); box.append(c4);
    }).catch(function (e) { box.replaceChildren(el('div', 'empty', 'Could not load RQ1: ' + e)); });
  }

  // ---------------------------------------------------------------- RQ2: quality attributes and code smells in title and description
  var rq2Loaded = false;
  function showRq2() {
    if (rq2Loaded) return;
    var box = $('#stats-rq2');
    fetch('/api/rq2').then(function (r) { return r.json(); }).then(function (d) {
      box.replaceChildren();
      if (!d.available) { box.append(el('div', 'empty', 'The RQ2 files were not found. Put the RQ2 folder in Aidev-v3-dataset on the server.')); return; }
      rq2Loaded = true;
      var hero = el('section', 'hero'); hero.append(el('h1', '', 'RQ2: quality attributes'),
        el('p', '', 'What quality attributes do AI coding agents and humans consider when describing refactoring? Here: which internal quality attributes, external quality attributes and code smells appear in the title and the description of the pull requests.')); box.append(hero);

      var S = {}; d.summary.forEach(function (r) { S[r.group + '|' + r.who + '|' + r.field] = r; });
      var GROUPS = ['Internal Quality Attribute', 'External Quality Attribute', 'Code Smell'];
      var FIELDS = [['title', 'Title'], ['description', 'Description'], ['both', 'Title and description']];
      var g = function (grp, who, f) { return S[grp + '|' + who + '|' + f]; };

      var how = dashCard('How the search works');
      var ul = el('ul', 'howlist');
      ['Population and text: the same PRs and the same title and description as RQ1 (' + fmt(g(GROUPS[0], 'Agent', 'both').PRs) + ' Agent, ' + fmt(g(GROUPS[0], 'Human', 'both').PRs) + ' Human PRs).',
       'Terms: the Specific SAR list with three groups: internal quality attributes (12), external quality attributes (32) and code smells (31 entries). A cell with several terms counts once, under its first term; known misspellings are matched too and shown corrected.',
       'Matching: a term matches where a word starts with it; phrases match as written; case is ignored. A PR counts once per entry and field.'].forEach(function (t) { ul.append(el('li', '', t)); });
      how.append(ul); box.append(how);

      var kp = el('div', 'kpis');
      [['Agent PRs: external attribute', g(GROUPS[1], 'Agent', 'both').pct_with_match + '%', fmt(g(GROUPS[1], 'Agent', 'both').PRs_with_match) + ' of ' + fmt(g(GROUPS[1], 'Agent', 'both').PRs)],
       ['Human PRs: external attribute', g(GROUPS[1], 'Human', 'both').pct_with_match + '%', fmt(g(GROUPS[1], 'Human', 'both').PRs_with_match) + ' of ' + fmt(g(GROUPS[1], 'Human', 'both').PRs)],
       ['Agent PRs: internal attribute', g(GROUPS[0], 'Agent', 'both').pct_with_match + '%', fmt(g(GROUPS[0], 'Agent', 'both').PRs_with_match) + ' of ' + fmt(g(GROUPS[0], 'Agent', 'both').PRs)],
       ['Human PRs: internal attribute', g(GROUPS[0], 'Human', 'both').pct_with_match + '%', fmt(g(GROUPS[0], 'Human', 'both').PRs_with_match) + ' of ' + fmt(g(GROUPS[0], 'Human', 'both').PRs)]].forEach(function (k) {
        var c = el('div', 'kpi'); c.append(el('div', 'kl', k[0]), el('div', 'kv', k[1]), el('div', 'ks', k[2])); kp.append(c); });
      box.append(kp);

      var c1 = dashCard('PRs that mention a term of each group', 'Share of the PRs of each group, title and description together');
      c1.append(legendKey());
      c1.append(bars(GROUPS.map(function (x) { return { label: x, a: Number(g(x, 'Agent', 'both').pct_with_match), b: Number(g(x, 'Human', 'both').pct_with_match) }; }),
                     { max: 100, fmt: function (v) { return v.toFixed(1) + '%'; } }));
      box.append(c1);

      var c3 = dashCard('Quality attributes and code smells in the PRs', 'Each term with the number of PRs that contain it. Most frequent first, three per row.');
      var open = el('a', 'btn', 'Open this table as a web page'); open.href = '/rq2/rq2_keyword_table.html?view=1'; open.target = '_blank'; open.rel = 'noopener'; c3.append(open);
      var wrap = el('div', 'twrap'), tb = el('table', 'ttab kwtab kw3'), hh = el('tr');
      var th1 = el('th', '', 'Human PRs'); th1.colSpan = 3; var th2 = el('th', 'kwd', 'Agent PRs'); th2.colSpan = 3; hh.append(th1, th2); tb.append(hh);
      var lastG = '', lastF = '';
      d.grid.forEach(function (r) {
        if (r[0] !== lastG) { lastG = r[0]; lastF = ''; var gr = el('tr', 'sub'); var a = el('td', '', r[0]); a.colSpan = 3; var b = el('td', 'kwd', r[0]); b.colSpan = 3; gr.append(a, b); tb.append(gr); }
        if (r[1] !== lastF) { lastF = r[1]; var fr = el('tr', 'sub2'); var a2 = el('td', '', r[1]); a2.colSpan = 3; var b2 = el('td', 'kwd', r[1]); b2.colSpan = 3; fr.append(a2, b2); tb.append(fr); }
        var tr = el('tr'); r.slice(2).forEach(function (v, j) {
          var td = el('td', j === 3 ? 'kwd' : '');
          var m = /^(.*) \((\d[\d,]*)\)$/.exec(v || '');
          if (m) { td.append(el('b', '', m[1]), ' ', el('span', 'kwn', m[2])); } else if (v) { td.append(el('span', 'kwn', v)); }
          tr.append(td); });
        tb.append(tr); });
      wrap.append(tb); c3.append(wrap); box.append(c3);

      var c4 = dashCard('Download the script and the results', 'The script that did all of this and every file it wrote');
      var all = el('a', 'btn primary', 'Download everything (zip)'); all.href = '/rq2.zip'; c4.append(all);
      var list = el('div', 'dllist');
      d.files.forEach(function (f) {
        var row = el('div', 'dlrow'), info = el('div', 'dlinfo');
        var nm = el('div', 'dlname'); nm.append(el('span', 'dlkind ' + f.kind.toLowerCase(), f.kind), ' ', el('code', '', f.name)); info.append(nm, el('div', 'dldesc', f.desc));
        var right = el('div', 'dlright'); right.append(el('span', 'dlsize', size(f.size)));
        var a = el('a', 'btn', 'Download'); a.href = '/rq2/' + encodeURIComponent(f.name); a.setAttribute('download', f.name); right.append(a);
        row.append(info, right); list.append(row); });
      c4.append(list); box.append(c4);
    }).catch(function (e) { box.replaceChildren(el('div', 'empty', 'Could not load RQ2: ' + e)); });
  }

  // ---------------------------------------------------------------- RQ3: refactoring operations (analyses A to G)
  var rq3Loaded = false;
  function showRq3() {
    if (rq3Loaded) return;
    var box = $('#stats-rq3');
    fetch('/api/rq3').then(function (r) { return r.json(); }).then(function (d) {
      box.replaceChildren();
      if (!d.available) { box.append(el('div', 'empty', 'The RQ3 files were not found. Put the RQ3 folder in Aidev-v3-dataset on the server.')); return; }
      rq3Loaded = true;
      var LANGS = ['Java', 'Kotlin', 'Python', 'TypeScript', 'JavaScript', 'C', 'C++'];
      var n2 = function (v) { return v === '' || v === undefined ? '' : Number(v).toFixed(2); };
      var sg = function (v) { if (v === '' || v === undefined) return ''; var x = Number(v); return (x > 0 ? '+' : '') + x.toFixed(2); };
      var hero = el('section', 'hero'); hero.append(el('h1', '', 'RQ3: refactoring operations'),
        el('p', '', 'How do refactoring operations of AI coding agents differ from those of humans? Seven languages; the PRs with at least one detected refactoring (11,348 PRs: 10,207 Agent and 1,141 Human that pass the authorship check).')); box.append(hero);

      var how = dashCard('How the tables are built');
      var ul = el('ul', 'howlist');
      ['Population: the same Agent and Human PRs as RQ1 and RQ2 (analysed, with at least one detected refactoring), in Java, Kotlin, Python, TypeScript, JavaScript, C and C++. PRs where RefactoringMiner failed are not counted as zero. RQ3 does not use the PR text.',
       'Analysis A counts every detected refactoring operation and lists the ten most frequent per language and group; Others is everything else.',
       'Analysis B counts the refactorings in each PR and reports mean, median and interquartile range per PR, and refactorings per commit (total refactorings divided by total analysed commits).',
       'Analysis C is the difference in mean refactorings per PR (Agent minus Human) with a 95% bootstrap interval, after removing the top 1% of PRs, and with counts capped at the 99th percentile. For groups under 100 PRs (Kotlin and C Human) the outlier column shows the range when each single PR is left out.',
       'Analysis D adds the number of distinct refactoring types per PR (diversity); it partly reflects volume. Analysis F compares equal numbers of Agent and Human PRs drawn at random within each language and PR-size quartile (supplementary). Analysis G compares PRs inside repositories that contain both groups, matched on repository, PR-size quartile and commit count. For F and G the 95% interval comes from a bootstrap that resamples whole repositories and repeats the balanced draw or the matching in every resample; the spread over the 1,000 draws alone only shows sensitivity to which PRs are drawn. An interval is not reported when fewer than 20 PRs per group are matched, fewer than 5 repositories contribute, or the bootstrap is degenerate; those rows show counts only.'].forEach(function (t) { ul.append(el('li', '', t)); });
      how.append(ul); box.append(how);

      // Analysis A
      var cA = dashCard('Analysis A: top 10 refactoring operations', 'Number of detected refactorings, per language, Human PRs and Agent PRs');
      LANGS.forEach(function (L) {
        var rows = d.top10.filter(function (r) { return r.language === L; });
        var H = rows.filter(function (r) { return r.group === 'Human'; }), A = rows.filter(function (r) { return r.group === 'Agent'; });
        cA.append(el('h4', 'rq3lang', L));
        var wrap = el('div', 'twrap'), tb = el('table', 'ttab kwtab'), hh = el('tr');
        ['Rank', 'Human PRs: operation', 'Count', 'Agent PRs: operation', 'Count'].forEach(function (x, i) { var th = el('th', i === 3 ? 'kwd' : (i === 2 || i === 4 ? 'num' : ''), x); hh.append(th); }); tb.append(hh);
        for (var i = 0; i < H.length; i++) {
          var tr = el('tr'); var a = H[i] || {}, b = A[i] || {};
          tr.append(el('td', '', a.rank === 'Others' ? '' : a.rank), el('td', '', a.operation || ''), el('td', 'num', a.count ? fmt(a.count) : ''), el('td', 'kwd', b.operation || ''), el('td', 'num', b.count ? fmt(b.count) : ''));
          tb.append(tr); }
        wrap.append(tb); cA.append(wrap); });
      box.append(cA);

      // Analysis B
      var cB = dashCard('Analysis B: refactorings per PR and per commit', 'Mean, median and interquartile range of the refactorings in a PR; refactorings per commit = total refactorings / total analysed commits');
      var wrapB = el('div', 'twrap'), tbB = el('table', 'ttab'), hb = el('tr');
      ['Language', 'Group', 'PRs', 'Mean/PR', 'Median/PR', 'IQR', 'Refactorings/commit'].forEach(function (x, i) { hb.append(el('th', i > 1 ? 'num' : '', x)); }); tbB.append(hb);
      var order = {}; LANGS.forEach(function (l, i) { order[l] = i; });
      d.summary.filter(function (r) { return r.language in order; }).sort(function (x, y) { return order[x.language] - order[y.language] || (x.group < y.group ? -1 : 1); }).forEach(function (r, i, arr) {
        var tr = el('tr'); var first = i === 0 || arr[i - 1].language !== r.language;
        [first ? r.language : '', r.group, fmt(r.PRs), n2(r.mean_per_PR), n2(r.median_per_PR), n2(r.IQR), n2(r.refactorings_per_commit)].forEach(function (v, j) { tr.append(el('td', j > 1 ? 'num' : '', String(v))); }); tbB.append(tr); });
      wrapB.append(tbB); cB.append(wrapB); box.append(cB);

      // Analysis C
      var cC = dashCard('Analysis C: uncertainty and outlier sensitivity', 'Difference in mean refactorings per PR, Agent minus Human. A negative number means Human PRs have more.');
      var wrapC = el('div', 'twrap'), tbC = el('table', 'ttab'), hc = el('tr');
      ['Language', 'Original difference', '95% CI', 'After outlier removal', 'After winsorization'].forEach(function (x, i) { hc.append(el('th', i ? 'num' : '', x)); }); tbC.append(hc);
      LANGS.forEach(function (L) {
        var r = d.table_c.filter(function (x) { return x.language === L; })[0]; if (!r) return;
        var out = r.after_outlier_removal !== '' ? sg(r.after_outlier_removal) : (r.leave_one_out_min !== '' ? 'leave-one-out: ' + sg(r.leave_one_out_min) + ' to ' + sg(r.leave_one_out_max) : '');
        var tr = el('tr'); [L, sg(r.original_difference), n2(r.CI_low) + ' to ' + n2(r.CI_high), out, sg(r.after_winsorization)].forEach(function (v, j) { tr.append(el('td', j ? 'num' : '', v)); }); tbC.append(tr); });
      wrapC.append(tbC); cC.append(wrapC); box.append(cC);

      // Analysis D
      var cD = dashCard('Analysis D: volume and refactoring-type diversity', 'Refactorings per PR (volume) and distinct refactoring types per PR (diversity); difference = Agent minus Human with 95% bootstrap CI. Diversity partly reflects volume.');
      var wrapD = el('div', 'twrap'), tbD = el('table', 'ttab'), hd = el('tr');
      ['Language', 'Agent mean refactorings', 'Human mean refactorings', 'Difference (95% CI)', 'Agent mean types', 'Human mean types', 'Difference (95% CI)'].forEach(function (x, i) { hd.append(el('th', i ? 'num' : '', x)); }); tbD.append(hd);
      (d.table_d || []).forEach(function (r) {
        var tr = el('tr'); [r.language, n2(r.Agent_mean_R), n2(r.Human_mean_R), sg(r.diff_R_agent_minus_human) + ' (' + n2(r.diff_R_CI_low) + ' to ' + n2(r.diff_R_CI_high) + ')', n2(r.Agent_mean_D), n2(r.Human_mean_D), sg(r.diff_D_agent_minus_human) + ' (' + n2(r.diff_D_CI_low) + ' to ' + n2(r.diff_D_CI_high) + ')'].forEach(function (v, j) { tr.append(el('td', j ? 'num' : '', v)); }); tbD.append(tr); });
      wrapD.append(tbD); cD.append(wrapD); box.append(cD);

      // Analysis F
      var rg = function (a, b) { return a === '' || a === undefined ? 'not estimated' : n2(a) + ' to ' + n2(b); };
      var rd = function (a, b) { return a === '' || a === undefined ? '' : n2(a) + ' to ' + n2(b); };
      var cF = dashCard('Analysis F: stratified comparison by language and PR size (supplementary)', 'Equal numbers of Agent and Human PRs drawn at random within each language and size quartile (1,000 draws); difference = Agent minus Human. The 95% interval resamples whole repositories (5,000 resamples) and repeats the balanced draw in each; the range over the draws only shows sensitivity to which Agent PRs are drawn.');
      var wrapF = el('div', 'twrap'), tbF = el('table', 'ttab'), hf = el('tr');
      ['Language', 'Human PRs used', 'Repositories', 'Agent mean', 'Human mean', 'Difference', '95% CI (repository bootstrap)', 'Range over draws', 'Valid resamples'].forEach(function (x, i) { hf.append(el('th', i ? 'num' : '', x)); }); tbF.append(hf);
      (d.table_f || []).forEach(function (r) {
        var tr = el('tr'); [r.language, fmt(r.human_PRs_used), fmt(r.repos_contributing), n2(r.mean_R_agent), n2(r.mean_R_human), sg(r.diff_agent_minus_human), rg(r.CI_low, r.CI_high), rd(r.draw_range_low, r.draw_range_high), r.valid_replicates === '' || r.valid_replicates === undefined ? '' : fmt(r.valid_replicates)].forEach(function (v, j) { tr.append(el('td', j ? 'num' : '', v)); }); tbF.append(tr); });
      wrapF.append(tbF); cF.append(wrapF);
      cF.append(el('p', 'tnote', 'No interval is reported when fewer than 5 repositories contribute, fewer than 90% of the resamples are valid, or the bootstrap is degenerate.'));
      box.append(cF);

      // Analysis G
      var cG = dashCard('Analysis G: matched comparison within shared repositories', 'Agent and Human PRs from repositories that contain both, matched on repository, PR-size quartile and commit bin. Rows with fewer than 20 matched PRs per group show counts only: no means, difference or interval.');
      var wrapG = el('div', 'twrap'), tbG = el('table', 'ttab'), hg = el('tr');
      ['Language', 'Shared repos', 'Repos with matched PRs', 'Matched PRs per group', 'Agent mean', 'Human mean', 'Difference', '95% CI (repository bootstrap)', 'Range over draws', 'Valid resamples', 'Enough matched'].forEach(function (x, i) { hg.append(el('th', i && i < 10 ? 'num' : '', x)); }); tbG.append(hg);
      (d.table_g || []).forEach(function (r) {
        var ci = r.enough_matched === 'yes' ? rg(r.CI_low, r.CI_high) : 'not estimated';
        var tr = el('tr'); [r.language, fmt(r.shared_repos), fmt(r.repos_contributing), fmt(r.matched_PRs_per_group), n2(r.mean_R_agent), n2(r.mean_R_human), sg(r.diff_agent_minus_human), ci, rd(r.draw_range_low, r.draw_range_high), r.valid_replicates === '' || r.valid_replicates === undefined ? '' : fmt(r.valid_replicates), r.enough_matched].forEach(function (v, j) { tr.append(el('td', j && j < 10 ? 'num' : '', v)); }); tbG.append(tr); });
      wrapG.append(tbG); cG.append(wrapG);
      cG.append(el('p', 'tnote', 'The matched sample covers only the repositories that contain both groups, so it is a small part of all Agent PRs. The interval resamples whole repositories and repeats the matching in every resample, so it includes repository-level variation; the range over the 1,000 draws only shows sensitivity to which PRs are drawn. Where the interval includes zero, the matched comparison does not show a difference.'));
      box.append(cG);

      var open = el('a', 'btn', 'Open all RQ3 tables as a web page'); open.href = '/rq3/rq3_tables.html?view=1'; open.target = '_blank'; open.rel = 'noopener'; box.append(open);

      var c4 = dashCard('Download the script and the results', 'The script that did all of this and every file it wrote');
      var all = el('a', 'btn primary', 'Download everything (zip)'); all.href = '/rq3.zip'; c4.append(all);
      var list = el('div', 'dllist');
      d.files.forEach(function (f) {
        var row = el('div', 'dlrow'), info = el('div', 'dlinfo');
        var nm = el('div', 'dlname'); nm.append(el('span', 'dlkind ' + f.kind.toLowerCase(), f.kind), ' ', el('code', '', f.name)); info.append(nm, el('div', 'dldesc', f.desc));
        var right = el('div', 'dlright'); right.append(el('span', 'dlsize', size(f.size)));
        var a = el('a', 'btn', 'Download'); a.href = '/rq3/' + encodeURIComponent(f.name); a.setAttribute('download', f.name); right.append(a);
        row.append(info, right); list.append(row); });
      c4.append(list); box.append(c4);
    }).catch(function (e) { box.replaceChildren(el('div', 'empty', 'Could not load RQ3: ' + e)); });
  }

  // ---------------------------------------------------------------- RQ4: code review effort
  var rq4Loaded = false;
  function showRq4() {
    if (rq4Loaded) return;
    var box = $('#stats-rq4');
    fetch('/api/rq4').then(function (r) { return r.json(); }).then(function (d) {
      box.replaceChildren();
      if (!d.available) { box.append(el('div', 'empty', 'The RQ4 files were not found. Put the RQ4 folder in Aidev-v3-dataset on the server.')); return; }
      rq4Loaded = true;
      var T = d.table || [];
      var hero = el('section', 'hero'); hero.append(el('h1', '', 'RQ4: code review effort'),
        el('p', '', 'How do agentic refactoring reviews compare to humans’ refactoring reviews in terms of code review effort? Merged Agent and Human pull requests that have at least one detected refactoring, ten effort measures.')); box.append(hero);

      var how = dashCard('How the table is built');
      var ul = el('ul', 'howlist');
      ['Population: the merged Agent and Human PRs among the PRs with at least one detected refactoring (7,107 merged PRs: 6,188 Agent and 919 Human). PRs for which GitHub returned no data are left out (35 PRs).',
       'Data: read from GitHub for every PR (size, commits, reviews, comments and review requests).',
       'Measures follow the replication scripts: time to close = merged minus created (hours); description length = characters; code churn = additions plus deletions; review iterations = number of reviews; total comments = general plus inline review comments; reviewer responsiveness = average hours from a review request (or the PR creation) to each review.',
       'Statistics: Mann–Whitney U test (two-sided) and Cliff’s delta. A positive delta means the Agent values are larger. Magnitude: Negligible below 0.147, Small below 0.33, Medium below 0.474, Large from 0.474.'].forEach(function (t) { ul.append(el('li', '', t)); });
      how.append(ul); box.append(how);

      if (T.length) {
        var kp = el('div', 'kpis');
        [['Agent PRs', fmt(Number(T[0]['Agent n'])), 'merged, in the table'], ['Human PRs', fmt(Number(T[0]['Human n'])), 'merged, in the table']].forEach(function (k) {
          var c = el('div', 'kpi'); c.append(el('div', 'kl', k[0]), el('div', 'kv', k[1]), el('div', 'ks', k[2])); kp.append(c); });
        box.append(kp);
      }
      var num = function (v) { var x = Number(v); return Number.isInteger(x) ? x.toLocaleString('en-US') : x.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); };
      var pv = function (v) { var x = Number(v); return x < 0.001 ? '< 0.001' : x.toFixed(3); };
      var sg = function (v) { var x = Number(v); return (x > 0 ? '+' : '') + x.toFixed(3); };
      var Q = ['Min', 'Q1', 'Median', 'Mean', 'Q3', 'Max'];

      var c1 = dashCard('Review effort of Agent PRs and Human PRs', 'Minimum, quartiles, mean and maximum per measure, and the comparison of the two groups');
      var wrap = el('div', 'twrap'), tb = el('table', 'ttab'), h1 = el('tr'), h2 = el('tr');
      var th = function (t, cls, span, rows) { var x = el('th', cls, t); if (span) x.colSpan = span; if (rows) x.rowSpan = rows; return x; };
      h1.append(th('Metric', '', 0, 2), th('Agent PRs', 'kwd', 6), th('Human PRs', 'kwd', 6), th('Statistical analysis', 'kwd', 3));
      Q.forEach(function (q, i) { h2.append(th(q, 'num' + (i === 0 ? ' kwd' : ''))); });
      Q.forEach(function (q, i) { h2.append(th(q, 'num' + (i === 0 ? ' kwd' : ''))); });
      h2.append(th('P-value', 'num kwd'), th('Cliff’s δ', 'num'), th('Magnitude', ''));
      tb.append(h1, h2);
      T.forEach(function (r) {
        var tr = el('tr'), resp = r.Metric.indexOf('Reviewer_Responsiveness') === 0;
        tr.append(el('td', '', r.Metric + (resp ? ' *' : '')));
        ['Agent', 'Human'].forEach(function (g) { Q.forEach(function (q, i) { tr.append(el('td', 'num' + (i === 0 ? ' kwd' : ''), num(r[g + ' ' + q]))); }); });
        tr.append(el('td', 'num kwd', pv(r['P-value'])), el('td', 'num', sg(r.Cliffs_delta)), el('td', '', r.Magnitude));
        tb.append(tr); });
      wrap.append(tb); c1.append(wrap);
      var rr = T.filter(function (r) { return r.Metric.indexOf('Reviewer_Responsiveness') === 0; })[0];
      if (rr) c1.append(el('p', 'tnote', '* Reviewer responsiveness covers only PRs with at least one review: ' + fmt(Number(rr['Agent n'])) + ' Agent PRs and ' + fmt(Number(rr['Human n'])) + ' Human PRs. The means of additions, deletions and changed files are driven by a few very large PRs; the medians are the more reliable numbers.'));
      box.append(c1);

      var open = el('a', 'btn', 'Open the RQ4 table as a web page'); open.href = '/rq4/rq4_table.html?view=1'; open.target = '_blank'; open.rel = 'noopener'; box.append(open);

      var c4 = dashCard('Download the script and the results', 'The scripts that did all of this and every file they wrote');
      var all = el('a', 'btn primary', 'Download everything (zip)'); all.href = '/rq4.zip'; c4.append(all);
      var list = el('div', 'dllist');
      d.files.forEach(function (f) {
        var row = el('div', 'dlrow'), info = el('div', 'dlinfo');
        var nm = el('div', 'dlname'); nm.append(el('span', 'dlkind ' + f.kind.toLowerCase(), f.kind), ' ', el('code', '', f.name)); info.append(nm, el('div', 'dldesc', f.desc));
        var right = el('div', 'dlright'); right.append(el('span', 'dlsize', size(f.size)));
        var a = el('a', 'btn', 'Download'); a.href = '/rq4/' + encodeURIComponent(f.name); a.setAttribute('download', f.name); right.append(a);
        row.append(info, right); list.append(row); });
      c4.append(list); box.append(c4);
    }).catch(function (e) { box.replaceChildren(el('div', 'empty', 'Could not load RQ4: ' + e)); });
  }

  function view() {
    var h = location.hash, rv = h === '#results', rq = h === '#stats-rq1', rq2 = h === '#stats-rq2', rq3 = h === '#stats-rq3', rq4 = h === '#stats-rq4', sv = h === '#stats' || rq || rq2 || rq3 || rq4, bv = !rv && !sv;
    document.body.classList.toggle('rv', !bv);
    $('#view-results').hidden = !rv; $('#view-stats').hidden = !sv; $('#view-browse').hidden = !bv;
    $('#stats-tables').hidden = rq || rq2 || rq3 || rq4; $('#stats-rq1').hidden = !rq; $('#stats-rq2').hidden = !rq2; $('#stats-rq3').hidden = !rq3; $('#stats-rq4').hidden = !rq4;
    $('#sub-tables').classList.toggle('on', !rq && !rq2 && !rq3 && !rq4); $('#sub-rq1').classList.toggle('on', rq); $('#sub-rq2').classList.toggle('on', rq2); $('#sub-rq3').classList.toggle('on', rq3); $('#sub-rq4').classList.toggle('on', rq4);
    $('#nav-results').classList.toggle('on', rv); $('#nav-stats').classList.toggle('on', sv); $('#nav-browse').classList.toggle('on', bv);
    if (rv) showResults(); else if (rq) showRq1(); else if (rq2) showRq2(); else if (rq3) showRq3(); else if (rq4) showRq4(); else if (sv) showStats(); else run();
    window.scrollTo(0, 0);
  }

  function reset() { state = fresh(); $('#q').value = '';
    document.querySelectorAll('#f-min button').forEach(function (b) { b.setAttribute('aria-pressed', b.dataset.v === '' ? 'true' : 'false'); }); run(); }

  $('#form').onsubmit = function (e) { e.preventDefault(); state.offset = 0; run(); };
  $('#q').oninput = function () { clearTimeout(timer); timer = setTimeout(function () { state.offset = 0; run(); }, 350); };
  ['#in-repo', '#in-file', '#in-desc', '#f-sort', '#f-limit'].forEach(function (s) { $(s).onchange = function () { state.offset = 0; run(); }; });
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
