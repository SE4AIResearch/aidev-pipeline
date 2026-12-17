(function () {
  'use strict';
  var B = '/v5';                                  // everything of the v5 section is served under /v5/
  var $ = function (s) { return document.querySelector(s); };
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  var fresh = function () { return { label: [], agent: [], language: [], status: [], type: [], min: '', max: '', offset: 0, sel: null }; };
  var state = fresh();
  var LABEL = { pure_agent: 'Agent', pure_human: 'Human', hybrid: 'Hybrid', unclassified: 'Unclassified' };
  var AGENT = { '(human table)': 'Human table' };
  var timer = null, seq = 0;
  var STATUS = { 'analysed': 'Analysed', 'not analysed': 'Not analysed' };
  var fmt = function (n) { return Number(n || 0).toLocaleString('en-US'); };

  function params() {
    var p = new URLSearchParams();
    p.set('q', $('#q').value.trim());
    var scope = [];
    if ($('#in-repo').checked) scope.push('repo'); if ($('#in-file').checked) scope.push('file'); if ($('#in-desc').checked) scope.push('desc');
    p.set('in', scope.join(','));
    ['label', 'agent', 'language', 'status', 'type'].forEach(function (k) { if (state[k].length) p.set(k, state[k].join('|')); });
    if (state.min) p.set('min', state.min);
    if (state.max) p.set('max', state.max);
    p.set('sort', $('#f-sort').value); p.set('limit', $('#f-limit').value); p.set('offset', state.offset);
    return p;
  }

  var TIP = {
    scope: 'Choose where your search words are looked for.',
    repo: 'The repository name and the pull request title.',
    file: 'The names of the files that were refactored.',
    desc: 'The text RefactoringMiner wrote for each refactoring.',
    label: 'Agent = written only by an AI agent. Human = written only by a person. Hybrid = both took part. Unclassified = could not be decided.',
    agent: 'Which AI coding agent opened the pull request.',
    language: 'The main programming language of the repository.',
    type: 'Show PRs with at least one refactoring of this type. One PR can have several types, so these numbers do not add up to the total.',
    min: 'Only PRs with at least this many refactorings. 1+ hides PRs with none.',
    max: 'Only PRs with at most this many refactorings.',
    status: 'Analysed = RefactoringMiner ran successfully on the PR. Not analysed = not run on it, so it has no refactoring data.'
  };
  var ITEM_TIP = {
    pure_agent: 'Written only by an AI agent.', pure_human: 'Written only by a person.', hybrid: 'Both an agent and a person took part.', unclassified: 'Could not be decided.',
    'analysed': 'RefactoringMiner ran successfully on these PRs.', 'not analysed': 'RefactoringMiner was not run on these PRs, so they have no refactoring data.',
    'Other languages': 'Languages outside the 40 shown. Included in the total.', 'Not recorded': 'No language is stored for these PRs.'
  };
  function tipRow(row, key, name) { row.title = ITEM_TIP[name] || TIP[key]; }
  function addTips() {
    var set = function (sel, t) { var n = $(sel); if (n) n.title = t; };
    set('#l-scope', TIP.scope); set('#in-repo', TIP.repo); set('#in-file', TIP.file); set('#in-desc', TIP.desc);
    [['#f-label-list', 'label'], ['#f-agent-list', 'agent'], ['#f-language-list', 'language'], ['#f-type-list', 'type'], ['#f-status-list', 'status'], ['#f-min', 'min'], ['#f-max', 'max']].forEach(function (x) {
      var n = $(x[0]); var g = n && n.closest('.fgroup'); var l = g && g.querySelector('.flabel'); if (l) l.title = TIP[x[1]];
      if (x[1] === 'min' || x[1] === 'max') n.title = TIP[x[1]];
    });
    document.querySelectorAll('#in-repo, #in-file, #in-desc').forEach(function (c) { if (c.parentNode) c.parentNode.title = c.title; });
  }

  function facet(boxId, key, items, label, finder) {
    var box = $(boxId); box.replaceChildren();
    var needle = finder ? finder.value.trim().toLowerCase() : '';
    items.forEach(function (it) {
      var text = label ? label(it.name) : it.name;
      if (needle && text.toLowerCase().indexOf(needle) < 0) return;
      if (it.static) { var sr = el('div', 'frow static'); tipRow(sr, key, it.name); sr.append(el('span', 't', text), el('span', 'n', fmt(it.n))); box.append(sr); return; }
      var row = el('label', 'frow'); tipRow(row, key, it.name); var cb = el('input'); cb.type = 'checkbox';
      cb.checked = state[key].indexOf(it.name) >= 0; cb.disabled = !it.n && !cb.checked && !state[key].length;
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
    if (r.analysed) { meta.append(badge(r.n_ref + ' refactoring' + (r.n_ref === 1 ? '' : 's'), r.n_ref ? 'good' : '')); meta.append(badge(r.n_commits + ' commit' + (r.n_commits === 1 ? '' : 's'))); }
    else meta.append(badge('Not analysed', ''));
    if (r.cotrailer) meta.append(badge('human co-author trailer'));
    c.append(meta);
    if (r.top && r.top.length) c.append(el('div', 'snip', r.top.map(function (t) { return t[0] + (t[1] > 1 ? ' ×' + t[1] : ''); }).join(' · ')));
    c.onclick = function () { select(r.pr_id); };
    return c;
  }

  var RMV = '';
  function header(m) {
    if (m.rm_version) RMV = 'RefactoringMiner ' + m.rm_version;
    $('#total-main').textContent = fmt(m.total) + ' PRs in v5';
    $('#total-sub').textContent = RMV;
  }

  function render(d, keepSel) {
    header(d.meta);
    facet('#f-label-list', 'label', d.facets.label, function (n) { return LABEL[n] || n; });
    facet('#f-agent-list', 'agent', d.facets.agent, function (n) { return AGENT[n] || n; });
    facet('#f-language-list', 'language', d.facets.language);
    facet('#f-status-list', 'status', d.facets.status, function (n) { return STATUS[n] || n; });
    facet('#f-type-list', 'type', d.facets.type, null, $('#find-type'));
    var n = state.label.length + state.agent.length + state.language.length + state.status.length + state.type.length + (state.min ? 1 : 0) + (state.max ? 1 : 0);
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

  // first visit: the data can take a while to load, so say so if the first answer is slow
  var firstLoad = true;
  function loadNote(show) {
    var n = $('#loadnote');
    if (!n && show) { n = el('div', 'loadnote', 'This is a large dataset, so the first load can take up to about 2 minutes. Please keep this page open.'); n.id = 'loadnote'; n.setAttribute('role', 'status'); $('#form').after(n); }
    if (n) n.hidden = !show;
  }
  function run() {
    var my = ++seq;
    var slow = firstLoad ? setTimeout(function () { loadNote(true); }, 800) : null;
    var done = function () { if (slow) { clearTimeout(slow); slow = null; } if (firstLoad) { firstLoad = false; loadNote(false); } };
    fetch(B + '/api/search?' + params().toString()).then(function (r) { return r.json(); }).then(function (d) {
      if (d && d.loading) { if (my === seq) { loadNote(true); setTimeout(function () { if (my === seq) { seq--; run(); } }, 5000); } return; }   // the server is still opening the search index: ask again in 5 s
      done(); if (my === seq) render(d); }).catch(function (e) {
      done();
      var box = $('#results'); box.replaceChildren(); var d = el('div', 'empty'); d.append(el('h3', '', 'Could not load results'), el('div', '', String(e))); box.append(d);
    });
  }

  function select(id) {
    state.sel = id;
    document.querySelectorAll('.card.sel').forEach(function (n) { n.classList.remove('sel'); });
    var c = document.querySelector('.card[data-id="' + id + '"]'); if (c) c.classList.add('sel');
    var pv = $('#preview'); pv.replaceChildren(el('div', 'empty', 'Loading…'));
    fetch(B + '/api/pr?id=' + encodeURIComponent(id)).then(function (r) { return r.json(); }).then(function (d) {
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
        body.append(el('div', 'pvmeta', 'RefactoringMiner run: ' + (d.analysed ? 'analysed' : 'not analysed') + ' · ' + d.n_commits + ' commits · ' + d.n_ref + ' refactorings' + (d.message && !d.analysed ? ' · ' + d.message : '')));
        var tc = el('div', 'tcount'); d.types.forEach(function (t) { tc.append(badge(t[0] + ' ' + t[1], 'cat')); }); body.append(tc);
        if (d.refactorings.length) {
          var t = el('table', 'rlist'); var h = el('tr'); ['Type', 'File', 'Description'].forEach(function (x) { h.append(el('th', '', x)); }); t.append(h);
          d.refactorings.forEach(function (r) {
            var tr = el('tr'); tr.append(el('td', '', r.type), el('td', 'f', (r.right_file || r.left_file || '') + (r.right_line ? ':' + r.right_line : '')), el('td', '', r.description || '')); t.append(tr);
          });
          body.append(t);
          if (d.truncated) body.append(el('div', 'note', 'Showing the first ' + d.refactorings.length + ' refactorings.'));
        } else if (d.analysed) body.append(el('div', 'empty', 'No refactorings were found in this pull request.'));
      } else if (d.note) body.append(el('div', 'empty', d.note));
      pv.append(head, body); pv.scrollTop = 0;
    });
  }

  function bars(rows, opt) {            // rows: [{label, a, b, note}] horizontal paired bars
    var box = el('div', 'bars'), max = opt.max || 100;
    rows.forEach(function (r) {
      var row = el('div', 'brow'); row.append(el('div', 'bl', r.label));
      var col = el('div', 'bcol'), mx = r.max || max;
      [['a', r.a], ['h', r.b]].forEach(function (x) {
        if (x[1] === null || x[1] === undefined) return;
        var line = el('div', 'bline'), track = el('div', 'btrack'), fill = el('div', 'bfill ' + x[0]);
        fill.style.width = Math.max(x[1] / (mx || 1) * 100, 0.8) + '%'; track.append(fill);
        line.append(track, el('span', 'bv', opt.fmt(x[1]))); col.append(line);
      });
      row.append(col); if (r.note) row.append(el('div', 'bn', r.note)); box.append(row);
    });
    return box;
  }
  function dashCard(title, sub) { var c = el('section', 'dcard'); c.append(el('h3', '', title)); if (sub) c.append(el('p', 'dsub', sub)); return c; }
  function legendKey() { var k = el('div', 'chkey'); k.append(el('span', 'k a', 'Agent'), el('span', 'k h', 'Human')); return k; }

  var dashLoaded = false, stLoaded = false, STATS = null;
  function getStats() { return STATS ? Promise.resolve(STATS) : fetch(B + '/api/stats').then(function (r) { return r.json(); }).then(function (d) { STATS = d; return d; }); }

  // ---- a calm, living Results page: cards fade in as they scroll into view, bars grow, numbers count up (off for reduced motion)
  var LV_IO = null;
  function countUp(n) {
    var raw = n.textContent; if (!/^[\d,]+$/.test(raw.trim())) return;
    var end = Number(raw.replace(/,/g, '')), t0 = null;
    function step(t) { if (t0 === null) t0 = t; var k = Math.min((t - t0) / 900, 1), e = 1 - Math.pow(1 - k, 3); n.textContent = k < 1 ? fmt(Math.round(end * e)) : raw; if (k < 1) requestAnimationFrame(step); }
    n.textContent = '0'; requestAnimationFrame(step);
  }
  function lvShow(n) {
    n.classList.add('in');
    n.querySelectorAll('[data-w]').forEach(function (b) { var host = b.closest('.rqbox'); if (host && host !== n) return; requestAnimationFrame(function () { b.style.width = b.dataset.w; }); });
    n.querySelectorAll('.kv').forEach(countUp);
  }
  function liven(root) {
    if ((window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) || !('IntersectionObserver' in window)) return;
    if (!LV_IO) LV_IO = new IntersectionObserver(function (es) { es.forEach(function (e) { if (e.isIntersecting) { LV_IO.unobserve(e.target); lvShow(e.target); } }); }, { threshold: 0.1 });
    var i = 0;
    root.querySelectorAll('.kpi, .dcard, .rqbox, .tcard').forEach(function (n) {
      if (n.dataset.lv) return; n.dataset.lv = '1'; n.classList.add('lv'); n.style.transitionDelay = (Math.min(i++, 8) * 0.05) + 's';
      n.querySelectorAll('.bfill, .fok, .fmiss').forEach(function (b) { if (!b.dataset.w) { b.dataset.w = b.style.width; b.style.width = '0'; } });
      LV_IO.observe(n); });
  }

  // pipeline diagram (v5: dataset -> Agent PRs -> select -> RefactoringMiner -> database -> analyses); shown on the Overview page
  function pipelineDiagram(x) {
    var fl = el('div', 'rpflow');
    function bx(xx, y, n, a, b2, w) { w = w || 118; return '<g><rect x="' + xx + '" y="' + y + '" width="' + w + '" height="62" rx="10" class="rpbox"/><circle cx="' + (xx + 16) + '" cy="' + (y + 16) + '" r="10" class="rpdot"/><text x="' + (xx + 16) + '" y="' + (y + 20) + '" text-anchor="middle" class="rpn">' + n + '</text><text x="' + (xx + w / 2) + '" y="' + (y + 40) + '" text-anchor="middle" class="rpt">' + a + '</text><text x="' + (xx + w / 2) + '" y="' + (y + 55) + '" text-anchor="middle" class="rps">' + b2 + '</text></g>'; }
    var sv = '<svg viewBox="0 0 680 222" role="img" aria-label="Pipeline from dataset to research questions"><defs><marker id="rpar" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L8,4 L0,8 z" class="rparr"/></marker></defs>';
    var xs = [0, 140, 280, 420, 560];
    [['1', 'Dataset', x.dataset ? fmt(x.dataset.prs) + ' PRs' : 'AIDev v5'], ['2', 'Agent PRs', fmt(x.total.prs)], ['3', 'Select', fmt(x.selected.prs) + ' PRs'], ['4', 'RefactoringMiner', 'commit by commit'], ['5', 'Database', fmt(x.analysed.agent) + ' analysed']].forEach(function (b, n) { sv += bx(xs[n], 8, b[0], b[1], b[2]); if (n < 4) sv += '<line x1="' + (xs[n] + 118) + '" y1="39" x2="' + (xs[n + 1] - 2) + '" y2="39" class="rpln" marker-end="url(#rpar)"/>'; });
    var x6 = [20, 150, 280, 410, 540];
    [['6a', 'Tables', 'Statistics'], ['6b', 'RQ1', 'keywords'], ['6c', 'RQ2', 'quality, smells'], ['6d', 'RQ3', 'operations'], ['6e', 'RQ4', 'review effort']].forEach(function (b, n) { sv += '<path d="M619,70 L619,100 L' + (x6[n] + 57) + ',100 L' + (x6[n] + 57) + ',150" class="rpln" fill="none" marker-end="url(#rpar)"/>' + bx(x6[n], 152, b[0], b[1], b[2], 114); });
    sv += '</svg>';
    fl.innerHTML = sv; return fl;
  }

  function showResults() {
    if (dashLoaded) return;
    getStats().then(function (d) {
      var x = d.dash, box = $('#dash'); box.replaceChildren();
      if (!x || x.error || !x.split) { box.append(el('div', 'empty', 'No statistics found yet. Put stats.json next to the v5 database.')); return; }
      dashLoaded = true; $('#total-main').textContent = fmt(x.dataset ? x.dataset.prs : x.total.prs) + ' PRs in v5'; $('#total-sub').textContent = fmt(x.dataset ? x.dataset.repos : x.total.repos) + ' repositories' + (RMV ? ' · ' + RMV : '');
      var kp = el('div', 'kpis');
      [['Agent PRs in v5', fmt(x.total.prs), fmt(x.total.repos) + ' repositories'], ['Merged', fmt(x.total.merged), (100 * x.total.merged / x.total.prs).toFixed(1) + '% of the PRs'],
       ['Selected for RefactoringMiner', fmt(x.selected.prs), fmt(x.selected.repos) + ' repositories'],
       ['Analysed', fmt(x.analysed.agent), (100 * x.analysed.agent / x.selected.prs).toFixed(1) + '% of the selected PRs']].forEach(function (k) {
        var c = el('div', 'kpi'); c.append(el('div', 'kl', k[0]), el('div', 'kv', k[1]), el('div', 'ks', k[2])); kp.append(c); });
      box.append(kp);
      var pd = dashCard('How the study was built', 'From the public dataset to the research questions, step by step. AIDev v5 is used for Agent PRs only.'); pd.append(pipelineDiagram(x)); box.append(pd);
      var grid = el('div', 'dgrid');
      var c1 = dashCard('Which agents opened the pull requests', 'All ' + fmt(x.total.prs) + ' Agent PRs, by agent');
      var sp = el('div', 'bars'); c1.append(sp); grid.append(c1);
      var agentsOnce = function () { getJson(B + '/api/search?limit=1&label=pure_agent').then(function (s) {
        if (s && s.loading) { setTimeout(agentsOnce, 5000); return; }      // still opening the search index: ask again in 5 s
        var ag = ((s && s.facets && s.facets.agent) || []).filter(function (r) { return r.n > 0; }).sort(function (p, q) { return q.n - p.n; });
        if (!ag.length) { sp.append(el('div', 'empty', 'The agent counts are not available yet.')); return; }
        var mx = ag[0].n, tot = ag.reduce(function (t, r) { return t + r.n; }, 0);
        ag.forEach(function (r) { var row = el('div', 'brow wide'); row.append(el('div', 'bl', AGENT[r.name] || r.name));
          var line = el('div', 'bline'), tr = el('div', 'btrack'), f = el('div', 'bfill n'); f.style.width = Math.max(r.n / mx * 100, 0.8) + '%'; tr.append(f);
          line.append(tr, el('span', 'bv', fmt(r.n) + ' · ' + (100 * r.n / tot).toFixed(1) + '%')); row.append(line); sp.append(row); });
        liven(box);
      }); };
      agentsOnce();
      var c2 = dashCard('From selection to analysis', 'PRs selected for RefactoringMiner and how many were analysed');
      var f0 = x.funnel.agent, tot = f0.selected, row = el('div', 'fun'); row.append(el('div', 'bl', 'Agent · ' + fmt(tot) + ' selected'));
      var track = el('div', 'ftrack'), ok = el('div', 'fok'), miss = el('div', 'fmiss');
      ok.style.width = (100 * f0.analysed / tot) + '%'; miss.style.width = (100 * f0.missed / tot) + '%'; track.append(ok, miss);
      row.append(track, el('div', 'bn', fmt(f0.analysed) + ' analysed · ' + fmt(f0.missed) + ' without results (errors or time-outs)')); c2.append(row);
      grid.append(c2); box.append(grid);
      liven(box);
      var go = el('a', 'btn primary gobtn', 'See all 6 tables →'); go.href = '#stats';
      rqFacts().then(function (F) {
        var sec = dashCard('How the numbers connect');
        var ol = el('ol', 'howlist');
        var li0 = el('li'); li0.append(el('b', '', fmt(x.total.prs) + ' Agent pull requests in v5. '),
          (x.dataset ? 'AIDev v5 holds ' + fmt(x.dataset.prs) + ' PRs in all; ' + (100 * x.total.prs / x.dataset.prs).toFixed(1) + '% are Agent PRs, the rest Hybrid or Unclassified (there is no Human group). ' : '') + 'Of the Agent PRs, ' + fmt(x.total.merged) + ' were merged · ' + fmt(x.total.prs - x.total.merged) + ' unmerged. This study uses the Agent PRs only.');
        ol.append(li0);
        var li1 = el('li'); li1.append(el('b', '', 'Selected ' + fmt(x.selected.prs) + ', analysed ' + fmt(x.analysed.agent) + '. '),
          'The selected PRs are the Agent PRs in Java, Kotlin, Python, TypeScript, JavaScript, C or C++ repositories. The remaining ' + fmt(f0.missed) + ' have no refactoring data (the clone or the PR could not be fetched, RefactoringMiner failed, or the run timed out), so they are left out of every analysis.');
        ol.append(li1);
        var li2 = el('li'); li2.append(el('b', '', 'The PRs behind each research question.'));
        var ul2 = el('ul', 'rqlist');
        INFO.forEach(function (info, i) {
          var q = F.rq[i], r = el('li'); r.append(el('b', '', 'RQ' + (i + 1) + ' · ' + info.short + ' – '),
            q ? fmt(q.n) + ' Agent PRs' + (i === 3 && F.rq4set ? ' (of the ' + fmt(F.rq4set) + ' merged PRs with at least one refactoring, those with usable GitHub data)' : '') : 'files not found on this server'); ul2.append(r); });
        li2.append(ul2); ol.append(li2); sec.append(ol); kp.after(sec);
        var q1 = F.rq[0];
        if (q1) {
          var c3 = dashCard('From analysis to the research questions', 'RQ1 to RQ3 use the analysed PRs in which RefactoringMiner found at least one refactoring; RQ4 uses the merged PRs of that set');
          var withRef = q1.n, merged = F.rq4set, an = x.analysed.agent;
          var r3 = el('div', 'fun'); r3.append(el('div', 'bl', 'Agent · ' + fmt(an) + ' analysed'));
          var t3 = el('div', 'ftrack'), o3 = el('div', 'fok'), m3 = el('div', 'fmiss');
          o3.style.width = (100 * withRef / an) + '%'; m3.style.width = (100 - 100 * withRef / an) + '%'; t3.append(o3, m3);
          r3.append(t3, el('div', 'bn', fmt(withRef) + ' with at least one refactoring (RQ1 to RQ3)' + (merged ? ' · ' + fmt(merged) + ' of them merged (RQ4)' : ''))); c3.append(r3);
          grid.append(c3);
        }
        box.append(rqGlance(F));
        box.append(go);
        liven(box);
      });
    });
  }

  // ---- the research questions on the Results page: one layout for all four (v5: Agent PRs only)
  var INFO = [
    { short: 'Documentation', name: 'Refactoring Documentation', question: 'How often do the title and the description of an Agent PR contain refactoring keywords?', measure: 'Agent PRs with at least one keyword (share of the PRs)' },
    { short: 'Quality attributes', name: 'Quality Attributes', question: 'Which quality attributes and code smells do the title and the description mention?', measure: 'Agent PRs that mention a term of each group (share of the PRs)' },
    { short: 'Operations', name: 'Refactoring Operations', question: 'How many refactorings does an Agent PR contain, and of which kinds?', measure: 'Mean refactorings per PR, by language' },
    { short: 'Review effort', name: 'Code Review Effort', question: 'How much review effort do merged Agent refactoring PRs get?', measure: 'Median of each effort measure, merged Agent PRs' }
  ];
  function getJson(u) { return fetch(u).then(function (r) { return r.json(); }).catch(function () { return null; }); }
  function rqFacts() {
    return Promise.all([getJson(B + '/api/rq1'), getJson(B + '/api/rq2'), getJson(B + '/api/rq3'), getJson(B + '/api/rq4'), getJson(B + '/api/downloads')]).then(function (r) {
      var F = { rq: [null, null, null, null], dl: {}, rq4set: null };
      ((r[4] && r[4].files) || []).forEach(function (f) { F.dl[f.key] = f; });
      var pct = function (v) { return v.toFixed(1) + '%'; }, two = function (v) { return v.toFixed(2); };
      var big = function (v) { return Number.isInteger(v) ? v.toLocaleString('en-US') : v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); };
      try {
        if (r[0] && r[0].available) {
          var S1 = {}; r[0].summary.forEach(function (x) { S1[x.label + '|' + x.field] = x; });
          F.rq[0] = { n: Number(S1['pure_agent|both'].PRs), max: 100, fmt: pct,
            rows: [['title', 'Title'], ['description', 'Description'], ['both', 'Title and description']].map(function (f) { return { label: f[1], a: Number(S1['pure_agent|' + f[0]].pct_with_match) }; }) };
        }
      } catch (e) { F.rq[0] = null; }
      try {
        if (r[1] && r[1].available) {
          var S2 = {}; r[1].summary.forEach(function (x) { S2[x.group + '|' + x.who + '|' + x.field] = x; });
          var G = [['Internal Quality Attribute', 'Internal attributes'], ['External Quality Attribute', 'External attributes'], ['Code Smell', 'Code smells']];
          F.rq[1] = { n: Number(S2[G[0][0] + '|Agent|both'].PRs), max: 100, fmt: pct,
            rows: G.map(function (g) { return { label: g[1], a: Number(S2[g[0] + '|Agent|both'].pct_with_match) }; }) };
        }
      } catch (e) { F.rq[1] = null; }
      try {
        if (r[2] && r[2].available) {
          var LANGS = ['Java', 'Kotlin', 'Python', 'TypeScript', 'JavaScript', 'C', 'C++'], ag = {}, nA = 0, allA = null;
          r[2].summary.forEach(function (x) {
            if (x.group !== 'Agent') return;
            if (/^all/i.test(x.language)) { allA = Number(x.PRs); return; }
            if (LANGS.indexOf(x.language) < 0) return;
            ag[x.language] = Number(x.mean_per_PR); nA += Number(x.PRs); });
          var mxv = Math.max.apply(null, LANGS.map(function (l) { return ag[l] || 0; }));
          F.rq[2] = { n: allA !== null ? allA : nA, max: mxv, fmt: two, rows: LANGS.map(function (l) { return { label: l, a: ag[l] }; }) };
        }
      } catch (e) { F.rq[2] = null; }
      try {
        if (r[3] && r[3].available && r[3].table && r[3].table.length) {
          var T = r[3].table;
          F.rq4set = r[3].set_size || null;
          F.rq[3] = { n: Number(T[0]['Agent n']), list: true, fmt: big,
            rows: T.map(function (m) { return { label: m.Metric.replace(/_/g, ' '), a: Number(m['Agent Median']) }; }) };
        }
      } catch (e) { F.rq[3] = null; }
      return F;
    });
  }
  function rqGlance(F) {
    var card = dashCard('The four research questions', 'AIDev v5, Agent PRs only');
    var grid = el('div', 'rqgrid');
    INFO.forEach(function (info, i) {
      var q = F.rq[i], b = el('div', 'rqbox'), head = el('div', 'rqhead'), tag = el('a', 'rqtag', 'RQ' + (i + 1));
      tag.href = '#research-rq' + (i + 1); head.append(tag, el('div', 'rqname', info.name)); b.append(head, el('div', 'rqq', info.question));
      if (!q) { b.append(el('div', 'empty', 'The RQ' + (i + 1) + ' files are not on this server.')); grid.append(b); return; }
      b.append(el('div', 'rqm', info.measure));
      if (q.list) {                         // one group only: the medians as a small table, not bars
        var tb = el('table', 'ttab'); q.rows.forEach(function (r) { var tr = el('tr'); tr.append(el('td', '', r.label), el('td', 'num', q.fmt(r.a))); tb.append(tr); });
        var w = el('div', 'twrap'); w.append(tb); b.append(w);
      } else b.append(bars(q.rows, { max: q.max, fmt: q.fmt }));
      grid.append(b); });
    card.append(grid); return card;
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

  /* stats-lines (v5: Agent PRs only; the table numbers follow the v3 tables they match) */
  var STLINE = {
    1: 'How the whole AIDev v5 dataset splits into Agent, Hybrid and Unclassified PRs, how many were merged, and in how many repositories. This study uses the Agent PRs.',
    5: 'The Agent PRs by programming language, with how many were merged and how many were not.',
    6: 'How big the analysed Agent PRs are, counted in commits, and the average number of commits per PR.',
    7: 'How many Agent PRs were merged and how many were not.',
    9: 'How many Agent PRs we gave to RefactoringMiner, by language.',
    11: 'For Agent PRs: the ten refactorings found most often in each language.'
  };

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
          if (STLINE[n]) c.append(el('p', 'tdesc', STLINE[n]));
          if ((n === 10 || n === 11 || n === 12) && t.cols[0] === 'Language') { langTable(c, t); box.append(c); return; }
          var wrap = el('div', 'twrap'), tb = el('table', 'ttab'), hr = el('tr');
          t.cols.forEach(function (x, i) { hr.append(el('th', (i && x.indexOf('Source') !== 0) ? 'num' : '', x)); }); tb.append(hr);
          t.rows.forEach(function (r, i) {
            var cls = (t.bold.indexOf(i) >= 0 ? 'tot' : '') + ((t.subs || []).indexOf(i) >= 0 ? ' sub' : ''), tr = el('tr', cls.trim());
            r.forEach(function (v, j) { var s = v === null || v === undefined ? '–' : typeof v === 'number' ? fmt(v) : v; tr.append(el('td', (j && t.cols[j].indexOf('Source') !== 0) ? 'num' : '', s)); }); tb.append(tr); });
          wrap.append(tb); c.append(wrap); box.append(c);
        });
      });
    });
  }


  // ---------------------------------------------------------------- RQ1: keyword search over title and description (v5: Agent PRs only)
  var rq1Loaded = false;
  function size(n) { return n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : n >= 1024 ? Math.round(n / 1024) + ' KB' : n + ' bytes'; }
  function kpis(list) {
    var kp = el('div', 'kpis');
    list.forEach(function (k) { var c = el('div', 'kpi'); c.append(el('div', 'kl', k[0]), el('div', 'kv', k[1]), el('div', 'ks', k[2])); kp.append(c); });
    return kp;
  }
  function method(title, steps) {
    var how = dashCard(title), ul = el('ul', 'howlist');
    steps.forEach(function (t) { var li = el('li', ''); li.append(el('strong', '', t[0]), document.createTextNode(t[1])); ul.append(li); });
    how.append(ul); return how;
  }
  function simpleTable(cols, rows, numFrom) {
    var wrap = el('div', 'twrap'), tb = el('table', 'ttab'), hr = el('tr');
    numFrom = numFrom === undefined ? 1 : numFrom;
    cols.forEach(function (x, i) { hr.append(el('th', i >= numFrom ? 'num' : '', x)); }); tb.append(hr);
    rows.forEach(function (r) { var tr = el('tr', r.cls || ''); (r.v || r).forEach(function (v, j) { tr.append(el('td', j >= numFrom ? 'num' : '', String(v === undefined || v === null ? '' : v))); }); tb.append(tr); });
    wrap.append(tb); return wrap;
  }
  // RQ3 "Others": the operations beyond the top 10, read from rq3_A_others.csv and shown under a clickable Others row
  function parseCsv(t) {
    var rows = [], row = [], f = '', q = false; t = t || '';
    for (var i = 0; i < t.length; i++) { var c = t[i];
      if (q) { if (c === '"') { if (t[i + 1] === '"') { f += '"'; i++; } else q = false; } else f += c; }
      else if (c === '"') q = true; else if (c === ',') { row.push(f); f = ''; }
      else if (c === '\n') { row.push(f.replace(/\r$/, '')); rows.push(row); row = []; f = ''; } else f += c; }
    if (f || row.length) { row.push(f); rows.push(row); }
    var h = rows.shift() || [];
    return rows.filter(function (r) { return r.length === h.length; }).map(function (r) { var o = {}; h.forEach(function (k, j) { o[k] = r[j]; }); return o; });
  }
  var _others = null;
  function loadOthers(base) {
    if (!_others) _others = fetch(base + '/rq3/rq3_A_others.csv').then(function (r) { return r.ok ? r.text() : ''; }).then(parseCsv).catch(function () { return []; });
    return _others;
  }
  // tr: the Others row; lists: [[rows of group 1], [rows of group 2]] -> one or two operation/count column pairs
  function othersToggle(tr, labelCell, lists) {
    var n = Math.max.apply(null, lists.map(function (l) { return l.length; }));
    if (!n) return;
    var counts = lists.map(function (l) { return l.length; }).join(' / ');
    labelCell.textContent = 'Others \u25B8';
    tr.classList.add('othtoggle'); tr.tabIndex = 0; tr.setAttribute('role', 'button'); tr.setAttribute('aria-expanded', 'false');
    tr.title = 'Show every operation counted under Others';
    var added = [];
    function toggle() {
      if (added.length) { added.forEach(function (x) { x.remove(); }); added = []; labelCell.textContent = 'Others \u25B8'; tr.setAttribute('aria-expanded', 'false'); return; }
      var after = tr;
      for (var i = 0; i < n; i++) {
        var r = el('tr', 'othrow'), rank = (lists[0][i] || lists[1] && lists[1][i] || {}).rank;
        r.append(el('td', '', rank || ''));
        lists.forEach(function (l, k) { var x = l[i] || {}; r.append(el('td', k ? 'kwd' : '', x.operation || ''), el('td', 'num', x.count ? fmt(Number(x.count)) : '')); });
        after.after(r); after = r; added.push(r); }
      labelCell.textContent = 'Others \u25BE'; tr.setAttribute('aria-expanded', 'true');
    }
    tr.addEventListener('click', toggle);
    tr.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(); } });
  }
  function openLink(text, href) { var a = el('a', 'btn', text); a.href = href; a.target = '_blank'; a.rel = 'noopener'; return a; }
  function dlCard(n, d, what) {
    var c4 = dashCard(what || 'Download the scripts and the results');
    var all = el('a', 'btn primary', 'Download everything (zip)'); all.href = B + '/rq' + n + '.zip'; c4.append(all);
    dlSections(c4, d.files, B + '/rq' + n + '/'); return c4;
  }
  var pc = function (v) { return Number(v).toFixed(1) + '%'; };

  function showRq1() {
    if (rq1Loaded) return;
    var box = $('#stats-rq1');
    fetch(B + '/api/rq1').then(function (r) { return r.json(); }).then(function (d) {
      box.replaceChildren();
      if (!d.available) { box.append(el('div', 'empty', 'The RQ1 files were not found. Put the RQ1 folder next to the v5 database on the server.')); return; }
      rq1Loaded = true;
      var hero = el('section', 'hero'); hero.append(el('h1', '', 'RQ1: Refactoring Documentation'),
        el('p', '', 'How do AI coding agents document their refactorings in pull-request titles and descriptions, in terms of density, diversity and focus? AIDev v5, Agent PRs only.')); box.append(hero);

      var S = {}; d.summary.forEach(function (r) { S[r.label + '|' + r.field] = r; });
      var A = function (f, all) { return S['pure_agent' + (all ? '' : ' (non-empty description only)') + '|' + f]; };
      var FIELDS = [['title', 'Title'], ['description', 'Description'], ['both', 'Title and description']];

      box.append(method('Method: how RQ1 is answered', [
        ['1. Select the PRs. ', 'Every Agent PR in AIDev v5 that RefactoringMiner analysed and in which it found at least one refactoring (' + fmt(A('both', true).PRs) + ' PRs). Each PR is used once (checked by PR id and by repository + number).'],
        ['2. Get the text. ', 'Title and description come from the AIDev v5 dataset. Where one was empty, it was looked up on GitHub; a PR that still has no description is searched on its title only.'],
        ['3. Search the keywords. ', 'The same keyword list as in v3 (the 546 unique entries of the SAR keyword list) is searched in the title, in the description, and in both together. A keyword matches where a word starts with it (“renam” finds renamed, renaming); phrases match as written; case is ignored.'],
        ['4. Count. ', 'A PR counts once per keyword and field, however often the word appears. For each field we report the share of PRs with at least one keyword, and which keywords are used most. As a check, the search is repeated with exact word matching.']
      ]));

      box.append(kpis([['Agent PRs searched', fmt(A('both', true).PRs), 'title and description'],
        ['With a keyword', A('both', true).pct_with_match + '%', fmt(A('both', true).PRs_with_match) + ' of ' + fmt(A('both', true).PRs)],
        ['Keyword in the title', A('title', true).pct_with_match + '%', fmt(A('title', true).PRs_with_match) + ' PRs'],
        ['Keyword in the description', A('description', true).pct_with_match + '%', fmt(A('description', true).PRs_with_match) + ' PRs']]));

      var c1 = dashCard('Agent PRs with at least one keyword', 'Share of the PRs, by where the keyword appears');
      c1.append(bars(FIELDS.map(function (f) { return { label: f[1], a: Number(A(f[0], true).pct_with_match) }; }), { max: 100, fmt: function (v) { return v.toFixed(1) + '%'; } }));
      box.append(c1);

      function avgTable(title, sub, all) {
        var c = dashCard(title, sub);
        c.append(simpleTable(['Where', 'PRs', 'PRs with a keyword', 'Share', 'Distinct keywords per PR', 'Matches per PR'],
          FIELDS.map(function (f) { var a = A(f[0], all); return [f[1], fmt(a.PRs), fmt(a.PRs_with_match), a.pct_with_match + '%', a.avg_distinct_keywords, a.avg_total_matches]; })));
        return c;
      }
      box.append(avgTable('Keywords per PR', 'Average number of different keywords and of matches in a PR', true));
      if (A('description', false)) box.append(avgTable('Only PRs that have a description', 'The same, leaving out the ' + fmt(A('both', true).PRs - A('description', false).PRs) + ' PRs whose description is empty', false));

      if (d.exact && d.exact.length) {
        var ce = dashCard('Check: exact word matching', 'The same search, counting a keyword only where it is a whole word, next to the main (word-start) result');
        ce.append(simpleTable(['Where', 'PRs', 'Share with a keyword (main)', 'Share (exact)', 'Distinct keywords per PR (main)', '(exact)', 'Matches per PR (main)', '(exact)'],
          d.exact.map(function (r) { var f = FIELDS.filter(function (x) { return x[0] === r.field; })[0]; return [f ? f[1] : r.field, fmt(r.PRs), r.pct_with_match_main + '%', r.pct_with_match_exact + '%', r.avg_distinct_keywords_main, r.avg_distinct_keywords_exact, r.avg_total_matches_main, r.avg_total_matches_exact]; })));
        box.append(ce);
      }

      var c3 = dashCard('Keywords in the Agent PRs', 'Each word with the number of PRs that contain it. Most frequent first, five per row.');
      c3.append(openLink('Open this table as a web page', B + '/rq1/rq1_keyword_table.html?view=1'));
      var wrap = el('div', 'twrap'), tb = el('table', 'ttab kwtab'), hh = el('tr');
      var th1 = el('th', '', 'Agent PRs'); th1.colSpan = 5; hh.append(th1); tb.append(hh);
      var last = '';
      d.grid.forEach(function (r) {
        if (r[0] !== last) { last = r[0]; var sr = el('tr', 'sub'); var a = el('td', '', r[0]); a.colSpan = 5; sr.append(a); tb.append(sr); }
        var tr = el('tr'); r.slice(1).forEach(function (v) {
          var td = el('td', ''); var m = /^(.*) \((\d+)\)$/.exec(v || ''); if (m) { td.append(el('b', '', m[1]), ' ', el('span', 'kwn', fmt(m[2]))); }
          tr.append(td); });
        tb.append(tr); });
      wrap.append(tb); c3.append(wrap); box.append(c3);

      box.append(dlCard(1, d, 'Download the script and the results'));
    }).catch(function (e) { box.replaceChildren(el('div', 'empty', 'Could not load RQ1: ' + e)); });
  }

  // ---------------------------------------------------------------- RQ2: quality attributes and code smells (v5: Agent PRs only)
  var rq2Loaded = false;
  function showRq2() {
    if (rq2Loaded) return;
    var box = $('#stats-rq2');
    fetch(B + '/api/rq2').then(function (r) { return r.json(); }).then(function (d) {
      box.replaceChildren();
      if (!d.available) { box.append(el('div', 'empty', 'The RQ2 files were not found. Put the RQ2 folder next to the v5 database on the server.')); return; }
      rq2Loaded = true;
      var hero = el('section', 'hero'); hero.append(el('h1', '', 'RQ2: Quality Attributes'),
        el('p', '', 'What quality attributes do AI coding agents consider when describing refactoring? AIDev v5, Agent PRs only.')); box.append(hero);

      var S = {}; d.summary.forEach(function (r) { S[r.group + '|' + r.who + '|' + r.field] = r; });
      var GROUPS = ['Internal Quality Attribute', 'External Quality Attribute', 'Code Smell'];
      var FIELDS = [['title', 'Title'], ['description', 'Description'], ['both', 'Title and description']];
      var g = function (grp, f) { return S[grp + '|Agent|' + f]; };

      box.append(method('Method: how RQ2 is answered', [
        ['1. Select the PRs and the text. ', 'The same PRs, and the same title and description, as RQ1 (' + fmt(g(GROUPS[0], 'both').PRs) + ' Agent PRs).'],
        ['2. Take the term list. ', 'The same list as in v3: the Specific SAR list, in three groups: internal quality attributes (12 entries), external quality attributes (32) and code smells (31). A cell with several terms counts once, under its first term; known misspellings are matched too and shown corrected.'],
        ['3. Search the terms. ', 'Each term is searched in the title, in the description, and in both together. A term matches where a word starts with it; phrases match as written; case is ignored.'],
        ['4. Count. ', 'A PR counts once per entry and field, however often the term appears. For each group of terms we report the share of PRs with at least one match, and which entries are used most.']
      ]));

      box.append(kpis([['Agent PRs searched', fmt(g(GROUPS[0], 'both').PRs), 'title and description'],
        ['Internal attribute', g(GROUPS[0], 'both').pct_with_match + '%', fmt(g(GROUPS[0], 'both').PRs_with_match) + ' PRs'],
        ['External attribute', g(GROUPS[1], 'both').pct_with_match + '%', fmt(g(GROUPS[1], 'both').PRs_with_match) + ' PRs'],
        ['Code smell', g(GROUPS[2], 'both').pct_with_match + '%', fmt(g(GROUPS[2], 'both').PRs_with_match) + ' PRs']]));

      var c1 = dashCard('Agent PRs that mention a term of each group', 'Share of the PRs, title and description together');
      c1.append(bars(GROUPS.map(function (x) { return { label: x, a: Number(g(x, 'both').pct_with_match) }; }), { max: 100, fmt: function (v) { return v.toFixed(1) + '%'; } }));
      box.append(c1);

      var c2 = dashCard('By where the term appears', 'Share of the PRs with at least one term of the group, and the average number of different entries per PR');
      var rows = [];
      GROUPS.forEach(function (x) { FIELDS.forEach(function (f, i) { var r = g(x, f[0]); rows.push([i ? '' : x, f[1], fmt(r.PRs_with_match), r.pct_with_match + '%', r.avg_distinct_entries]); }); });
      c2.append(simpleTable(['Group', 'Where', 'PRs with a term', 'Share', 'Entries per PR'], rows, 2)); box.append(c2);

      var c3 = dashCard('Quality attributes and code smells in the Agent PRs', 'Each term with the number of PRs that contain it. Most frequent first, three per row.');
      c3.append(openLink('Open this table as a web page', B + '/rq2/rq2_keyword_table.html?view=1'));
      var wrap = el('div', 'twrap'), tb = el('table', 'ttab kwtab kw3'), hh = el('tr');
      var th1 = el('th', '', 'Agent PRs'); th1.colSpan = 3; hh.append(th1); tb.append(hh);
      var lastG = '', lastF = '';
      d.grid.forEach(function (r) {
        if (r[0] !== lastG) { lastG = r[0]; lastF = ''; var gr = el('tr', 'sub'); var a = el('td', '', r[0]); a.colSpan = 3; gr.append(a); tb.append(gr); }
        if (r[1] !== lastF) { lastF = r[1]; var fr = el('tr', 'sub2'); var a2 = el('td', '', r[1]); a2.colSpan = 3; fr.append(a2); tb.append(fr); }
        var tr = el('tr'); r.slice(2).forEach(function (v) {
          var td = el('td', ''); var m = /^(.*) \((\d[\d,]*)\)$/.exec(v || '');
          if (m) { td.append(el('b', '', m[1]), ' ', el('span', 'kwn', fmt(m[2].replace(/,/g, '')))); } else if (v) { td.append(el('span', 'kwn', v)); }
          tr.append(td); });
        tb.append(tr); });
      wrap.append(tb); c3.append(wrap); box.append(c3);

      box.append(dlCard(2, d, 'Download the script and the results'));
    }).catch(function (e) { box.replaceChildren(el('div', 'empty', 'Could not load RQ2: ' + e)); });
  }

  // ---------------------------------------------------------------- RQ3: refactoring operations (v5: Agent PRs only)
  var rq3Loaded = false;
  function showRq3() {
    if (rq3Loaded) return;
    var box = $('#stats-rq3');
    fetch(B + '/api/rq3').then(function (r) { return r.json(); }).then(function (d) {
      box.replaceChildren();
      if (!d.available) { box.append(el('div', 'empty', 'The RQ3 files were not found. Put the RQ3 folder next to the v5 database on the server.')); return; }
      rq3Loaded = true;
      var LANGS = ['Java', 'Kotlin', 'Python', 'TypeScript', 'JavaScript', 'C', 'C++'];
      var n2 = function (v) { return v === '' || v === undefined ? '' : Number(v).toFixed(2); };
      var hero = el('section', 'hero'); hero.append(el('h1', '', 'RQ3: Refactoring Operations'),
        el('p', '', 'Which refactoring operations do AI coding agents perform, and how many per PR? AIDev v5, Agent PRs only.')); box.append(hero);

      box.append(method('Method: how RQ3 is answered', [
        ['1. Select the PRs. ', 'The same Agent PRs as RQ1 and RQ2 (analysed, with at least one detected refactoring), in seven languages: Java, Kotlin, Python, TypeScript, JavaScript, C and C++. PRs where RefactoringMiner failed are left out, not counted as zero. RQ3 does not use the PR text.'],
        ['2. Count the operations (A). ', 'Every detected refactoring is counted by type. For each language we list the ten most frequent operations; “Others” is everything else.'],
        ['3. Count per PR (B). ', 'We count the refactorings in each PR and report the mean, median and interquartile range, and refactorings per commit (total refactorings divided by total analysed commits).'],
        ['4. Diversity (D). ', 'The number of distinct refactoring types per PR, next to the number of refactorings. Diversity partly reflects volume.'],
        ['5. Size (E2) and a check. ', 'The size of each PR (lines and files changed) is fetched from GitHub, and the Spearman correlation shows how far refactorings per PR follow size and commits. As a check, the mean is recomputed without the PRs on which RefactoringMiner ran only partly.'],
        ['Not in v5. ', 'The v3 analyses that compare Agent with Human PRs (C, F, G and the within-repository checks) need a Human group, so v5 does not have them.']
      ]));

      var ag = {}, all = null;
      d.summary.forEach(function (x) { if (x.group !== 'Agent') return; if (/^all/i.test(x.language)) all = x; else ag[x.language] = x; });
      if (all) box.append(kpis([['Agent PRs analysed', fmt(all.PRs), 'with at least one refactoring'], ['Refactorings per PR', n2(all.mean_per_PR), 'mean · median ' + Number(all.median_per_PR)],
        ['Refactorings', fmt(all.refactorings), fmt(all.commits) + ' commits'], ['Refactorings per commit', Number(all.refactorings_per_commit).toFixed(2), 'all languages']]));
      var mx3 = Math.max.apply(null, LANGS.map(function (l) { return ag[l] ? Number(ag[l].mean_per_PR) : 0; }));
      var cv3 = dashCard('Refactorings per PR', 'Average number of detected refactorings in an Agent PR, by language');
      cv3.append(bars(LANGS.map(function (l) { return { label: l, a: ag[l] ? Number(ag[l].mean_per_PR) : null }; }), { max: mx3, fmt: function (v) { return v.toFixed(2); } }));
      box.append(cv3);

      // Analysis A
      var cA = dashCard('Analysis A: top 10 refactoring operations', 'Number of detected refactorings, per language, Agent PRs');
      var gA = el('div', 'rq3grid');
      LANGS.forEach(function (L) {
        var rows = d.top10.filter(function (r) { return r.language === L && r.group === 'Agent'; });
        if (!rows.length) return;
        var cell = el('div', ''); cell.append(el('h4', 'rq3lang', L));
        var wrapA = el('div', 'twrap'), tbA = el('table', 'ttab'), hA = el('tr');
        ['Rank', 'Operation', 'Count'].forEach(function (x, i) { hA.append(el('th', i === 2 ? 'num' : '', x)); }); tbA.append(hA);
        rows.forEach(function (r) {
          var tr = el('tr'), op = el('td', '', r.operation);
          tr.append(el('td', '', r.rank === 'Others' ? '' : r.rank), op, el('td', 'num', fmt(r.count))); tbA.append(tr);
          if (r.rank === 'Others') loadOthers(B).then(function (all) { othersToggle(tr, op, [all.filter(function (x) { return x.language === L && x.group === 'Agent'; })]); });
        });
        wrapA.append(tbA); cell.append(wrapA);
        gA.append(cell); });
      cA.append(gA); box.append(cA);

      // Analysis B
      var cB = dashCard('Analysis B: refactorings per PR and per commit', 'Mean, median and interquartile range of the refactorings in a PR; refactorings per commit = total refactorings / total analysed commits');
      cB.append(simpleTable(['Language', 'PRs', 'Mean/PR', 'Median/PR', 'Q1', 'Q3', 'IQR', 'Refactorings', 'Commits', 'Refactorings/commit'],
        d.summary.filter(function (r) { return r.group === 'Agent'; }).map(function (r) { return { cls: /^all/i.test(r.language) ? 'tot' : '', v: [r.language, fmt(r.PRs), n2(r.mean_per_PR), n2(r.median_per_PR), n2(r.Q1), n2(r.Q3), n2(r.IQR), fmt(r.refactorings), fmt(r.commits), Number(r.refactorings_per_commit).toFixed(3)] }; })));
      box.append(cB);

      // Analysis D
      var cD = dashCard('Analysis D: volume and refactoring-type diversity', 'Refactorings per PR (volume) and distinct refactoring types per PR (diversity). Diversity partly reflects volume.');
      cD.append(simpleTable(['Language', 'PRs', 'Mean refactorings', 'Median refactorings', 'Mean types', 'Median types', 'IQR of types'],
        (d.table_d || []).map(function (r) { return { cls: /^all/i.test(r.language) ? 'tot' : '', v: [r.language, fmt(r.Agent_PRs), n2(r.Agent_mean_R), n2(r.Agent_median_R), n2(r.Agent_mean_D), n2(r.Agent_median_D), n2(r.Agent_IQR_D)] }; })));
      box.append(cD);

      // Analysis E2
      if (d.table_e2 && d.table_e2.length) {
        var cE = dashCard('Analysis E2: PR size', 'Lines changed (additions plus deletions) and files changed per PR, from GitHub; Spearman correlation of refactorings per PR with size and with commits');
        cE.append(simpleTable(['Language', 'PRs', 'With size', 'Median lines', 'Mean lines', 'Q1', 'Q3', 'Median files', 'ρ refactorings vs size', 'ρ refactorings vs commits'],
          d.table_e2.map(function (r) { return { cls: /^all/i.test(r.language) ? 'tot' : '', v: [r.language, fmt(r.PRs), fmt(r.PRs_with_size), fmt(r.size_median), fmt(r.size_mean), fmt(r.size_Q1), fmt(r.size_Q3), fmt(r.changed_files_median), Number(r.spearman_R_vs_size).toFixed(2), Number(r.spearman_R_vs_commits).toFixed(2)] }; })));
        box.append(cE);
      }

      // check: partial runs
      if (d.sens && d.sens.length) {
        var cS = dashCard('Check: leaving out partial runs', 'Mean refactorings per PR with all PRs, and without the PRs on which RefactoringMiner ran only partly (it finished some commits but not all)');
        cS.append(simpleTable(['Language', 'PRs', 'Partial runs', 'Mean (all PRs)', 'Mean (complete runs only)'],
          d.sens.map(function (r) { return { cls: /^all/i.test(r.language) ? 'tot' : '', v: [r.language, fmt(r.PRs_agent), fmt(r.partial_agent), n2(r.mean_R_all), n2(r.mean_R_ok_only)] }; })));
        box.append(cS);
      }

      box.append(openLink('Open all RQ3 tables as a web page', B + '/rq3/rq3_tables.html?view=1'));
      box.append(dlCard(3, d));
    }).catch(function (e) { box.replaceChildren(el('div', 'empty', 'Could not load RQ3: ' + e)); });
  }

  // ---------------------------------------------------------------- RQ4: code review effort (v5: merged Agent PRs)
  var rq4Loaded = false;
  function showRq4() {
    if (rq4Loaded) return;
    var box = $('#stats-rq4');
    fetch(B + '/api/rq4').then(function (r) { return r.json(); }).then(function (d) {
      box.replaceChildren();
      if (!d.available) { box.append(el('div', 'empty', 'The RQ4 files were not found. Put the RQ4 folder next to the v5 database on the server.')); return; }
      rq4Loaded = true;
      var T = d.table || [];
      var num = function (v) { var x = Number(v); return Number.isInteger(x) ? x.toLocaleString('en-US') : x.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); };
      var hero = el('section', 'hero'); hero.append(el('h1', '', 'RQ4: Code Review Effort'),
        el('p', '', 'How much code review effort do merged refactoring PRs of AI coding agents receive? AIDev v5, Agent PRs only.')); box.append(hero);

      var nA = Math.max.apply(null, [0].concat(T.map(function (r) { return Number(r['Agent n']) || 0; }))), set = d.set_size || 0, miss = set - nA;
      var nTm = T.length ? Number(T[0]['Agent n']) : 0;   // Time_To_Merge row: PRs with a GitHub merge time before the creation time have none
      box.append(method('Method: how RQ4 is answered', [
        ['1. Select the PRs. ', 'The merged Agent PRs among those with at least one detected refactoring' + (set ? ' (' + fmt(set) + ' PRs). ' + (miss > 0 ? fmt(miss) + ' of them have no usable GitHub data and are left out, so the table uses ' + fmt(nA) + ' PRs.' : '') : '.') + (nTm && nA > nTm ? ' Time to merge uses ' + fmt(nTm) + ' PRs: for ' + fmt(nA - nTm) + ' PRs GitHub gives a merge time before the creation time.' : '')],
        ['2. Collect the review data. ', 'For every PR we read from GitHub its size, commits, reviews, comments and review requests, and who wrote each review and comment.'],
        ['3. Compute ten effort measures. ', 'The same measures as in v3: time to merge (merged minus created, in hours); description length (characters); code churn (additions plus deletions); review iterations (number of reviews); total comments (general plus inline review comments); reviewer responsiveness (average hours from a review request, or from the PR creation, to each review; only PRs with at least one review); and the size measures (additions, deletions, changed files, commits). Reviews and comments by the PR author and by bots are left out.'],
        ['4. Describe. ', 'For each measure we show the distribution (minimum, quartiles, mean, maximum). There is no Human group in v5, so there is no statistical test; instead we break the PRs down by agent and by code churn.']
      ]));

      var nr = (d.no_review || [])[0], tm = T.filter(function (r) { return /^Time_To_Merge/.test(r.Metric); })[0];
      box.append(kpis([['Merged Agent PRs', fmt(nA), 'in the table'],
        ['Time to merge', tm ? num(tm['Agent Median']) + ' h' : '–', 'median per PR'],
        ['No independent review', nr ? nr.Share_percent + '%' : '–', nr ? fmt(nr.Merged_without_independent_review) + ' PRs merged without a review or comment by someone else' : ''],
        ['With a review', T.filter(function (r) { return /^Reviewer_Responsiveness/.test(r.Metric); }).map(function (r) { return fmt(r['Agent n']); })[0] || '–', 'PRs behind reviewer responsiveness']]));

      var Q = ['Min', 'Q1', 'Median', 'Mean', 'Q3', 'Max'];
      var c1 = dashCard('Review effort of merged Agent PRs', 'Minimum, quartiles, mean and maximum per measure');
      c1.append(simpleTable(['Metric'].concat(Q).concat(['PRs']), T.map(function (r) { return [r.Metric].concat(Q.map(function (q) { return num(r['Agent ' + q]); })).concat([fmt(r['Agent n'])]); })));
      if (tm && Number(tm['Agent Min']) < 0) c1.append(el('p', 'tnote', 'A few PRs have a merge time slightly before their creation time in the GitHub data (minimum ' + num(tm['Agent Min']) + ' hours); they are kept as recorded.'));
      box.append(c1);
      box.append(openLink('Open the RQ4 table as a web page', B + '/rq4/rq4_table.html?view=1'));

      if (d.by_agent && d.by_agent.length) {
        var c2 = dashCard('By agent', 'Medians per agent. The agent is the resolved agent of each PR (the agent_resolved column), so the names differ slightly from the agent field of the dataset; for example Codegen appears here.');
        c2.append(simpleTable(['Agent', 'PRs', 'No independent review', 'Time to merge (h)', 'Review iterations', 'Total comments', 'Reviewer responsiveness (h)'],
          d.by_agent.slice().sort(function (p, q) { return Number(q.PRs) - Number(p.PRs); }).map(function (r) { return [r.Group, fmt(r.PRs), r.No_independent_review_percent + '%', num(r.Time_To_Merge_median), num(r.Review_Iterations_median), num(r.Total_Comments_median), num(r.Reviewer_Responsiveness_median)]; })));
        box.append(c2);
      }
      if (d.by_churn && d.by_churn.length) {
        var c3 = dashCard('By code churn', 'The PRs split into four equal groups by code churn (additions plus deletions), with the medians in each');
        c3.append(simpleTable(['Quartile', 'Churn from', 'to', 'PRs', 'No independent review', 'Time to merge (h)', 'Review iterations', 'Total comments', 'Reviewer responsiveness (h)'],
          d.by_churn.map(function (r) { return [r.Churn_quartile, fmt(r.Churn_min), fmt(r.Churn_max), fmt(r.Agent_n), r.Agent_no_independent_review_percent + '%', num(r.Time_To_Merge_Agent_median), num(r.Review_Iterations_Agent_median), num(r.Total_Comments_Agent_median), num(r.Reviewer_Responsiveness_Agent_median)]; })));
        box.append(c3);
      }

      box.append(dlCard(4, d));
    }).catch(function (e) { box.replaceChildren(el('div', 'empty', 'Could not load RQ4: ' + e)); });
  }

  /* dl-sections */
  function dlSections(card, files, base) {
    function row(f) {
      var r = el('div', 'dlrow'), info = el('div', 'dlinfo');
      var nm = el('div', 'dlname'); nm.append(el('span', 'dlkind ' + f.kind.toLowerCase(), f.kind), ' ', el('code', '', f.name));
      var desc = f.desc;
      if (/^Output file of the RQ\d script\.$/.test(desc || '') && /_exact\./.test(f.name)) desc = 'Exact-match variant of ' + f.name.replace('_exact', '') + '.';
      info.append(nm, el('div', 'dldesc', desc));
      var right = el('div', 'dlright'); right.append(el('span', 'dlsize', size(f.size)));
      var a = el('a', 'btn', 'Download'); a.href = base + encodeURIComponent(f.name); a.setAttribute('download', f.name); right.append(a);
      r.append(info, right); return r; }
    var sc = files.filter(function (f) { return /^script$/i.test(f.kind); });
    var oth = files.filter(function (f) { return !/^script$/i.test(f.kind); });
    [['Scripts', 'What each script does', sc], ['Outputs', 'Which output each file is', oth]].forEach(function (g) {
      if (!g[2].length) return;
      card.append(el('div', 'dlhead', g[0]));
      var list = el('div', 'dllist'); g[2].forEach(function (f) { list.append(row(f)); }); card.append(list); });
  }

  function showDatabase() {
    var box = $('#db-list');
    if (box.dataset.loaded) return;
    box.replaceChildren(el('div', 'empty', 'Loading ...'));
    fetch(B + '/api/downloads').then(function (r) { return r.json(); }).then(function (d) {
      box.dataset.loaded = '1';
      var parts = [];
      if (!d.available) parts.push(el('div', 'empty', 'The v5 database files are not on this server yet.'));
      else {
        function meta(f) {
          var m = el('div', 'dbmeta');
          [['PRs', fmt(f.prs)], ['Refactorings', fmt(f.refactorings)]].forEach(function (x) {
            var s2 = el('span', 'dbchip'); s2.append(el('span', 'dbk', x[0]), el('span', 'dbv', x[1])); m.append(s2); });
          m.append(el('code', 'rpfile', f.file)); return m; }
        function drow(f) {
          var row = el('div', 'dlrow dbfile'), info = el('div', 'dlinfo');
          info.append(el('div', 'dlname', ''), el('div', 'dldesc', f.description), meta(f));
          info.firstChild.append(el('strong', '', f.title));
          var right = el('div', 'dlright'); right.append(el('span', 'dlsize', size(f.size_gz)));
          var a = el('a', 'btn primary', f.csv ? 'SQLite' : 'Download'); a.href = B + '/download/' + encodeURIComponent(f.file); a.setAttribute('download', f.file); right.append(a);
          if (f.csv) { right.append(el('span', 'dlsize', size(f.size_csv))); var b2 = el('a', 'btn', 'CSV'); b2.href = B + '/download/' + encodeURIComponent(f.csv); b2.setAttribute('download', f.csv); right.append(b2); }
          row.append(info, right); return row; }
        var c = dashCard('1. Databases', 'The v5 study data (Agent PRs only) as SQLite databases and CSV files. Pick the one that fits what you want to do.');
        c.append(el('div', 'dbnote', 'SQLite (.db.gz): unzip it (for example: gunzip v5_full.db.gz) and open it with any SQLite tool or Python’s sqlite3. CSV (.zip), where offered: one CSV file per table of that SQLite file, with every row and column; the files open directly in Excel or any spreadsheet. The tables and columns are the same as in v3.'));
        var GRP = [
          ['Full database', 'Every Agent pull request in AIDev v5 with every refactoring RefactoringMiner found. Start here to explore the data or build your own analysis.', function (f) { return f.key === 'full'; }],
          ['Analysed pull requests', 'Only the pull requests RefactoringMiner analysed successfully, with their refactorings.', function (f) { return f.key === 'analysed'; }],
          ['One database per research question', 'Exactly the pull requests each research question uses, so its tables can be recomputed. Smaller and quicker to open.', function (f) { return f.key.indexOf('rq') === 0; }],
          ['One database per language', 'Every PR of one RefactoringMiner language with all its refactorings, as SQLite and as CSV.', function (f) { return f.key.indexOf('lang_') === 0; }],
          ['Merged or unmerged', 'All Agent PRs, split by merge status.', function (f) { return /^agent_/.test(f.key); }]
        ];
        var used = {};
        GRP.forEach(function (g) {
          var fl = d.files.filter(function (f) { if (used[f.key] || !g[2](f)) return false; used[f.key] = 1; return true; });
          if (!fl.length) return;
          var grp = el('div', 'dbgroup'), gh = el('div', 'dbghead'); gh.append(el('div', 'dbgtitle', g[0]), el('div', 'dbgcap', g[1])); grp.append(gh);
          var list = el('div', 'dllist'); fl.forEach(function (f) { list.append(drow(f)); }); grp.append(list); c.append(grp); });
        var rest = d.files.filter(function (f) { return !used[f.key]; });
        if (rest.length) { var og = el('div', 'dbgroup'), oh = el('div', 'dbghead'); oh.append(el('div', 'dbgtitle', 'Other files')); og.append(oh); var l2 = el('div', 'dllist'); rest.forEach(function (f) { l2.append(drow(f)); }); og.append(l2); c.append(og); }
        parts.push(c);
      }

      var CAT = {
        steps: [['p', 'Prepare the PRs', 'The AIDev v5 Agent PRs the pipeline runs on'], ['r', 'Run RefactoringMiner', 'Finds the refactorings in the selected commits and builds the database'], ['t', 'Tables', 'Tables 1, 5, 6, 7, 9 and 11'],
                ['x', 'PR text', 'Title and description of the analysed PRs, used by RQ1 and RQ2'], ['1', 'RQ1', 'Refactoring keywords in titles and descriptions'], ['2', 'RQ2', 'Quality attributes and code smells'],
                ['3', 'RQ3', 'Refactoring operations'], ['4', 'RQ4', 'Code review effort']],
        scripts: [['p', 'pipeline/prep_v5.py', 'Prepares the AIDev v5 Agent PRs for the RefactoringMiner run.'],
                  ['r', 'pipeline/2_setup_refminer.sh', 'Downloads RefactoringMiner 3.1.6 (needs Java 17 or newer and git).'],
                  ['r', 'pipeline/3_run_refminer.py', 'Clones each repository and runs RefactoringMiner on each selected commit. If some commits of a PR fail, the PR is kept with the commits that succeeded (partial).'],
                  ['r', 'pipeline/4_build_db.py', 'Builds the SQLite database from the RefactoringMiner results.'],
                  ['t', 'tables/make_tables_v5.py', 'Runs the table queries (the .sql files next to it) and writes one CSV per table.'],
                  ['x', 'extract_text.py', 'Reads id, title and description of the analysed PRs from all_pull_request.parquet and writes data/v5_pr_text.parquet.'],
                  ['1', 'RQ1/rq1_v5.py', 'Counts refactoring keywords in titles and descriptions.'],
                  ['1', 'RQ1/rq1_filled_text.csv', 'Saved PR text for titles and descriptions that are empty in AIDev v5 (used with --no-github).'],
                  ['2', 'RQ2/rq2_v5.py', 'Finds quality attributes and code smells in the text.'],
                  ['3', 'RQ3/rq3_size_fetch_v5.py', 'Fetches the size of each PR from GitHub.'],
                  ['3', 'RQ3/rq3_v5.py', 'Counts refactoring operations per PR and per commit.'],
                  ['4', 'RQ4/rq4_fetch_v5.py', 'Fetches PR details, reviews and comments from GitHub.'],
                  ['4', 'RQ4/rq4_fetch2_v5.py', 'Fetches the review-request events from GitHub.'],
                  ['4', 'RQ4/rq4_fetch3_v5.py', 'Fetches who wrote each review and comment, to leave out the PR author and bots.'],
                  ['4', 'RQ4/rq4_v5.py', 'Computes the review-effort measures and tables.']] };
      var RUN = {
        t: ['', 'python3 tables/make_tables_v5.py v5_full.db tables/output', ''],
        x: ['', 'python3 extract_text.py', 'Run it from the folder that holds data/refminer_v5.db; it reads data/aidev_v5/all_pull_request.parquet (or the folder in AIDEV_V5_RAW).'],
        '1': ['put rq1_filled_text.csv in the output folder and run ', 'python3 RQ1/rq1_v5.py --db v5_full.db --text data/v5_pr_text.parquet --out RQ1 --no-github', 'It writes every RQ1 result file to the output folder.'],
        '2': ['run RQ1 first, then run ', 'python3 RQ2/rq2_v5.py --text data/v5_pr_text.parquet --rq1 RQ1 --out RQ2', 'It writes every RQ2 result file to the output folder.'],
        '3': ['fetch the sizes (GitHub tokens in ~/.gh_tokens), then run ', 'python3 RQ3/rq3_v5.py --db v5_full.db --size-dirs RQ3/rq3_size --out RQ3', 'It writes every RQ3 result file to the output folder.'],
        '4': ['run the three fetch scripts (GitHub tokens in ~/.gh_tokens), then run ', 'python3 RQ4/rq4_v5.py --db v5_full.db --fetched RQ4/rq4_fetch --events RQ4/rq4_events --authors RQ4/rq4_fetch3 --out RQ4', 'It writes every RQ4 result file to the output folder.']
      };
      var sc = dashCard('2. Scripts', 'The main script of every step, in the order they run. The zip holds all of them plus the small helper files they call.');
      var top = el('div', 'rpdl'), g = el('a', 'btn primary', 'Download all the code (aidev-v5-code.zip)'); g.href = B + '/code/aidev-v5-code.zip'; g.setAttribute('download', 'aidev-v5-code.zip'); top.append(g); sc.append(top);
      fetch(B + '/code/aidev-v5-code.zip.sha256').then(function (r) { return r.ok ? r.text() : ''; }).then(function (t) { if (!t || t.charAt(0) === '{') return; var s = el('div', 'rpnote'); s.append(document.createTextNode('SHA-256 of aidev-v5-code.zip: '), el('code', '', t.split(/\s+/)[0])); top.after(s); }).catch(function () {});
      CAT.steps.forEach(function (st, i) {
        var rows = CAT.scripts.filter(function (x) { return x[0] === st[0]; });
        if (!rows.length) return;
        var sec = el('div', 'scstep'), hd = el('div', 'scsthead');
        hd.append(el('span', 'scnum', String(i + 1)), el('div', 'sctitle', '')); hd.lastChild.append(el('strong', '', st[1]), el('span', 'scsub', st[2])); sec.append(hd);
        rows.forEach(function (x) {
          var r = el('div', 'scrow'), l = el('div', 'scinfo');
          l.append(el('code', 'rpfile', x[1]), el('div', 'dldesc', x[2]));
          var a = el('a', 'btn', 'Download'); a.href = B + '/code/files/' + x[1]; a.setAttribute('download', x[1].split('/').pop());
          r.append(l, a); sec.append(r); });
        if (RUN[st[0]]) { var q = RUN[st[0]], n1 = el('div', 'rpnote'); n1.style.paddingLeft = '38px';
          n1.append(el('strong', '', 'How to run: '), document.createTextNode(q[0]), el('code', '', q[1]), document.createTextNode('.')); sec.append(n1);
          if (q[2]) { var n2 = el('div', 'rpnote', q[2]); n2.style.paddingLeft = '38px'; sec.append(n2); } }
        sc.append(sec); });
      sc.append(el('div', 'rpnote', 'Needs Python 3.11 or newer with pandas and pyarrow. The GitHub steps need tokens in ~/.gh_tokens. RefactoringMiner needs Java and, for the full run, a Slurm cluster. Unzip v5_full.db.gz from the Databases list first; the scripts read it wherever --db points.'));
      parts.push(sc);
      box.replaceChildren.apply(box, parts);
    }).catch(function (e) { box.replaceChildren(el('div', 'empty', 'Could not load the database files: ' + e)); });
  }

  function view() {
    var h = location.hash;
    var legacy = /^#stats-rq([1-4])$/.exec(h);                       // old links: #stats-rq1 ... -> the Research tab
    if (legacy) { location.replace('#research-rq' + legacy[1]); return; }
    if (h === '#research') { location.replace('#research-rq1'); return; }
    var rv = h === '#results', rq = h === '#research-rq1', rq2 = h === '#research-rq2', rq3 = h === '#research-rq3', rq4 = h === '#research-rq4',
        resv = rq || rq2 || rq3 || rq4, sv = h === '#stats', dv = h === '#database', bv = !rv && !sv && !resv && !dv;
    document.body.classList.toggle('rv', !bv);
    $('#view-database').hidden = !dv; $('#view-results').hidden = !rv; $('#view-stats').hidden = !sv; $('#view-research').hidden = !resv; $('#view-browse').hidden = !bv;
    $('#stats-rq1').hidden = !rq; $('#stats-rq2').hidden = !rq2; $('#stats-rq3').hidden = !rq3; $('#stats-rq4').hidden = !rq4;
    $('#sub-rq1').classList.toggle('on', rq); $('#sub-rq2').classList.toggle('on', rq2); $('#sub-rq3').classList.toggle('on', rq3); $('#sub-rq4').classList.toggle('on', rq4);
    $('#nav-database').classList.toggle('on', dv); $('#nav-results').classList.toggle('on', rv); $('#nav-stats').classList.toggle('on', sv); $('#nav-research').classList.toggle('on', resv); $('#nav-browse').classList.toggle('on', bv);
    if (dv) showDatabase(); else if (rv) showResults(); else if (rq) showRq1(); else if (rq2) showRq2(); else if (rq3) showRq3(); else if (rq4) showRq4(); else if (sv) showStats(); else run();
    window.scrollTo(0, 0);
  }

  function reset() { state = fresh(); $('#q').value = '';
    document.querySelectorAll('#f-min button, #f-max button').forEach(function (b) { b.setAttribute('aria-pressed', b.dataset.v === '' ? 'true' : 'false'); }); run(); }

  addTips();
  $('#form').onsubmit = function (e) { e.preventDefault(); state.offset = 0; run(); };
  $('#q').oninput = function () { clearTimeout(timer); timer = setTimeout(function () { state.offset = 0; run(); }, 350); };
  ['#in-repo', '#in-file', '#in-desc', '#f-sort', '#f-limit'].forEach(function (s) { $(s).onchange = function () { state.offset = 0; run(); }; });
  $('#find-type').oninput = function () { run(); };
  $('#f-clear').onclick = reset;
  document.querySelectorAll('#f-min button').forEach(function (b) { b.onclick = function () {
    state.min = b.dataset.v; document.querySelectorAll('#f-min button').forEach(function (x) { x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); }); state.offset = 0; run(); }; });
  document.querySelectorAll('#f-max button').forEach(function (b) { b.onclick = function () {
    state.max = b.dataset.v; document.querySelectorAll('#f-max button').forEach(function (x) { x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); }); state.offset = 0; run(); }; });
  $('#side-toggle').onclick = function () { var on = $('#side').classList.toggle('open'); this.setAttribute('aria-expanded', on ? 'true' : 'false'); };
  ['#view-stats', '#view-research', '#view-database'].forEach(function (s) {          // the other pages fill in after a fetch: animate what appears
    var n = $(s), t = null; if (!n) return;
    new MutationObserver(function () { clearTimeout(t); t = setTimeout(function () { liven(n); }, 60); }).observe(n, { childList: true, subtree: true }); });
  window.addEventListener('hashchange', view);
  view();
})();
