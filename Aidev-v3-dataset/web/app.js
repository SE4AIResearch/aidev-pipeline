(function () {
  'use strict';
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
    $('#total-main').textContent = fmt(m.total) + ' PRs in v3';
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
  function getStats() { return STATS ? Promise.resolve(STATS) : fetch('/api/stats').then(function (r) { return r.json(); }).then(function (d) { STATS = d; return d; }); }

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

  // pipeline diagram (dataset -> classify -> select -> RefactoringMiner -> database -> analyses); shown on the Overview page
  function pipelineDiagram() {
    var fl = el('div', 'rpflow');
    function bx(x, y, n, a, b2, w) { w = w || 118; return '<g><rect x="' + x + '" y="' + y + '" width="' + w + '" height="62" rx="10" class="rpbox"/><circle cx="' + (x + 16) + '" cy="' + (y + 16) + '" r="10" class="rpdot"/><text x="' + (x + 16) + '" y="' + (y + 20) + '" text-anchor="middle" class="rpn">' + n + '</text><text x="' + (x + w / 2) + '" y="' + (y + 40) + '" text-anchor="middle" class="rpt">' + a + '</text><text x="' + (x + w / 2) + '" y="' + (y + 55) + '" text-anchor="middle" class="rps">' + b2 + '</text></g>'; }
    var sv = '<svg viewBox="0 0 680 246" role="img" aria-label="Pipeline from dataset to research questions"><defs><marker id="rpar" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L8,4 L0,8 z" class="rparr"/></marker></defs>';
    var xs = [0, 140, 280, 420, 560];
    [['1', 'Dataset', 'Hugging Face'], ['2', 'Classify', 'Agent / Human'], ['3', 'Select', '40,431 PRs'], ['4', 'RefactoringMiner', 'every commit'], ['5', 'Database', '40,239 analysed']].forEach(function (b, n) { sv += bx(xs[n], 8, b[0], b[1], b[2]); if (n < 4) sv += '<line x1="' + (xs[n] + 118) + '" y1="39" x2="' + (xs[n + 1] - 2) + '" y2="39" class="rpln" marker-end="url(#rpar)"/>'; });
    var x6 = [0, 115, 230, 345, 460, 575];
    [['6a', 'Tables 1-12', 'Statistics'], ['6b', 'RQ1', 'keywords'], ['6c', 'RQ2', 'quality, smells'], ['6d', 'Authorship', '1,141 Human PRs'], ['6e', 'RQ3', 'operations'], ['6f', 'RQ4', 'review effort']].forEach(function (b, n) { sv += '<path d="M619,70 L619,100 L' + (x6[n] + 52) + ',100 L' + (x6[n] + 52) + ',150" class="rpln" fill="none" marker-end="url(#rpar)"/>' + bx(x6[n], 152, b[0], b[1], b[2], 104); });
    sv += '<text x="340" y="238" text-anchor="middle" class="rps">RQ1 to RQ3 use the same 11,348 PRs. Run 6d before 6e and 6f (they need its Human list).</text></svg>';
    fl.innerHTML = sv; return fl;
  }

  function showResults() {
    if (dashLoaded) return;
    getStats().then(function (d) {
      var x = d.dash, box = $('#dash'); box.replaceChildren();
      if (!x || x.error || !x.split) { box.append(el('div', 'empty', 'No statistics found yet. Put stats.json in the data folder.')); return; }
      dashLoaded = true; $('#total-main').textContent = fmt(x.total.prs) + ' PRs in v3'; $('#total-sub').textContent = fmt(x.total.repos) + ' repositories' + (RMV ? ' \u00b7 ' + RMV : '');
      var agent = x.split.filter(function (r) { return r.name === 'Agent'; })[0], human = x.split.filter(function (r) { return r.name === 'Human'; })[0];
      var kp = el('div', 'kpis');
      [['Pull requests in v3', fmt(x.total.prs), fmt(x.total.repos) + ' repositories'], ['Agent', fmt(agent.n), fmt(agent.repos) + ' repositories'],
       ['Human', fmt(human.n), fmt(human.repos) + ' repositories'], ['Selected for RefactoringMiner', fmt(x.selected.prs), fmt(x.selected.repos) + ' repositories'],
       ['Analysed', fmt(x.analysed.agent + x.analysed.human), fmt(x.analysed.agent) + ' agent · ' + fmt(x.analysed.human) + ' human']].forEach(function (k) {
        var c = el('div', 'kpi'); c.append(el('div', 'kl', k[0]), el('div', 'kv', k[1]), el('div', 'ks', k[2])); kp.append(c); });
      box.append(kp);
      var pd = dashCard('How the study was built', 'From the public dataset to the research questions, step by step'); pd.append(pipelineDiagram()); box.append(pd);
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
      grid.append(c2); box.append(grid);
      liven(box);
      var go = el('a', 'btn primary gobtn', 'See all 13 tables →'); go.href = '#stats';
      rqFacts().then(function (F) {
        // how the numbers connect: why the selected and analysed counts differ, and the size of each research question's set
        var dA = x.funnel.agent.missed, dH = x.funnel.human.missed, sec = dashCard('How the numbers connect');
        var ol = el('ol', 'howlist');
        var li0 = el('li'); li0.append(el('b', '', fmt(x.total.prs) + ' pull requests in v3. '),
          x.split.map(function (r) { return fmt(r.n) + ' ' + r.name.replace(/ \(.*\)/, '').toLowerCase(); }).join(' · ') + '.');
        ol.append(li0);
        var li1 = el('li'); li1.append(el('b', '', 'Selected ' + fmt(x.selected.prs) + ', analysed ' + fmt(x.analysed.agent + x.analysed.human) + '. '),
          'The remaining ' + fmt(dA + dH) + ' (' + fmt(dA) + ' Agent, ' + fmt(dH) + ' Human) are errors: GitHub has moved these pull requests or can no longer find them. They have no refactoring data, so they are left out of every analysis.');
        ol.append(li1);
        var li2 = el('li'); li2.append(el('b', '', 'The PRs behind each research question.'));
        var ul2 = el('ul', 'rqlist');
        INFO.forEach(function (info, i) {
          var q = F.rq[i], r = el('li'); r.append(el('b', '', 'RQ' + (i + 1) + ' · ' + info.short + ' – '),
            q ? fmt(q.n[0] + q.n[1]) + ' PRs (' + fmt(q.n[0]) + ' Agent · ' + fmt(q.n[1]) + ' Human)' : 'files not found on this server'); ul2.append(r); });
        li2.append(ul2); ol.append(li2); sec.append(ol); kp.after(sec);
        // analysis -> research questions: counts from the RQ files and the database files, nothing typed in by hand
        var q1 = F.rq[0], q4 = F.rq[3], dl4 = F.dl.rq4;
        if (q1) {
          var c3 = dashCard('From analysis to the research questions', 'RQ1 to RQ3 use the analysed PRs in which RefactoringMiner found at least one refactoring; RQ4 uses the merged PRs of that set');
          [['Agent', x.analysed.agent, 0, 'agent_prs'], ['Human', x.analysed.human, 1, 'human_prs']].forEach(function (f) {
            var withRef = q1.n[f[2]], merged = dl4 ? dl4[f[3]] : (q4 ? q4.n[f[2]] : null);
            var row = el('div', 'fun'); row.append(el('div', 'bl', f[0] + ' · ' + fmt(f[1]) + ' analysed'));
            var track = el('div', 'ftrack'), ok = el('div', 'fok'), miss = el('div', 'fmiss');
            ok.style.width = (100 * withRef / f[1]) + '%'; miss.style.width = (100 - 100 * withRef / f[1]) + '%'; track.append(ok, miss);
            row.append(track, el('div', 'bn', fmt(withRef) + ' with at least one refactoring (RQ1 to RQ3)' + (merged !== null ? ' · ' + fmt(merged) + ' of them merged (RQ4)' : ''))); c3.append(row); });
          grid.append(c3);
        }
        box.append(rqGlance(F));
        box.append(go);
        liven(box);
      });
    });
  }

  // ---- the research questions on the Results page: one layout for all four
  var INFO = [
    { short: 'Documentation', name: 'Refactoring Documentation', question: 'How often do the title and the description of a PR contain refactoring keywords?', measure: 'PRs with at least one keyword (share of the PRs)' },
    { short: 'Quality attributes', name: 'Quality Attributes', question: 'Which quality attributes and code smells do the title and the description mention?', measure: 'PRs that mention a term of each group (share of the PRs)' },
    { short: 'Operations', name: 'Refactoring Operations', question: 'How many refactorings does a PR contain, and of which kinds?', measure: 'Mean refactorings per PR, by language' },
    { short: 'Review effort', name: 'Code Review Effort', question: 'How much review effort do merged refactoring PRs need?', measure: 'Median of each effort measure (each pair is drawn to the larger of the two)' }
  ];
  function getJson(u) { return fetch(u).then(function (r) { return r.json(); }).catch(function () { return null; }); }
  function rqFacts() {
    return Promise.all([getJson('/api/rq1'), getJson('/api/rq2'), getJson('/api/rq3'), getJson('/api/rq4'), getJson('/api/downloads')]).then(function (r) {
      var F = { rq: [null, null, null, null], dl: {} };
      ((r[4] && r[4].files) || []).forEach(function (f) { F.dl[f.key] = f; });
      var pct = function (v) { return v.toFixed(1) + '%'; }, two = function (v) { return v.toFixed(2); };
      var big = function (v) { return Number.isInteger(v) ? v.toLocaleString('en-US') : v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); };
      try {
        if (r[0] && r[0].available) {
          var S1 = {}; r[0].summary.forEach(function (x) { S1[x.label + '|' + x.field] = x; });
          F.rq[0] = { n: [Number(S1['pure_agent|both'].PRs), Number(S1['pure_human|both'].PRs)], max: 100, fmt: pct,
            rows: [['title', 'Title'], ['description', 'Description'], ['both', 'Title and description']].map(function (f) { return { label: f[1], a: Number(S1['pure_agent|' + f[0]].pct_with_match), b: Number(S1['pure_human|' + f[0]].pct_with_match) }; }) };
        }
      } catch (e) { F.rq[0] = null; }
      try {
        if (r[1] && r[1].available) {
          var S2 = {}; r[1].summary.forEach(function (x) { S2[x.group + '|' + x.who + '|' + x.field] = x; });
          var G = [['Internal Quality Attribute', 'Internal attributes'], ['External Quality Attribute', 'External attributes'], ['Code Smell', 'Code smells']];
          F.rq[1] = { n: [Number(S2[G[0][0] + '|Agent|both'].PRs), Number(S2[G[0][0] + '|Human|both'].PRs)], max: 100, fmt: pct,
            rows: G.map(function (g) { return { label: g[1], a: Number(S2[g[0] + '|Agent|both'].pct_with_match), b: Number(S2[g[0] + '|Human|both'].pct_with_match) }; }) };
        }
      } catch (e) { F.rq[1] = null; }
      try {
        if (r[2] && r[2].available) {
          var LANGS = ['Java', 'Kotlin', 'Python', 'TypeScript', 'JavaScript', 'C', 'C++'], ag = {}, hu = {}, nA = 0, nH = 0, allA = null, allH = null;
          r[2].summary.forEach(function (x) {
            var isAll = /^all/i.test(x.language), isA = x.group === 'Agent';
            if (isAll) { if (isA) allA = Number(x.PRs); else allH = Number(x.PRs); return; }
            if (LANGS.indexOf(x.language) < 0) return;
            (isA ? ag : hu)[x.language] = Number(x.mean_per_PR); if (isA) nA += Number(x.PRs); else nH += Number(x.PRs); });
          var mxv = Math.max.apply(null, LANGS.map(function (l) { return Math.max(ag[l] || 0, hu[l] || 0); }));
          F.rq[2] = { n: [allA !== null ? allA : nA, allH !== null ? allH : nH], max: mxv, fmt: two, rows: LANGS.map(function (l) { return { label: l, a: ag[l], b: hu[l] }; }) };
        }
      } catch (e) { F.rq[2] = null; }
      try {
        if (r[3] && r[3].available && r[3].table && r[3].table.length) {
          var T = r[3].table;
          F.rq[3] = { n: [Number(T[0]['Agent n']), Number(T[0]['Human n'])], fmt: big,
            rows: T.map(function (m) { var a = Number(m['Agent Median']), h = Number(m['Human Median']); return { label: m.Metric.replace(/_/g, ' '), a: a, b: h, max: Math.max(a, h) || 1 }; }) };
        }
      } catch (e) { F.rq[3] = null; }
      return F;
    });
  }
  function rqGlance(F) {
    var card = dashCard('The four research questions');
    card.append(legendKey());
    var grid = el('div', 'rqgrid');
    INFO.forEach(function (info, i) {
      var q = F.rq[i], b = el('div', 'rqbox'), head = el('div', 'rqhead'), tag = el('a', 'rqtag', 'RQ' + (i + 1));
      tag.href = '#research-rq' + (i + 1); head.append(tag, el('div', 'rqname', info.name)); b.append(head, el('div', 'rqq', info.question));
      if (!q) { b.append(el('div', 'empty', 'The RQ' + (i + 1) + ' files are not on this server.')); grid.append(b); return; }
      b.append(el('div', 'rqm', info.measure), bars(q.rows, { max: q.max, fmt: q.fmt }));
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

  /* stats-lines */
  var STLINE = {
    1: 'How the whole dataset splits into Agent, Human, Hybrid and Unclassified PRs, and how many of each were merged.',
    2: 'The Human PRs by programming language, with how many were merged and how many were not.',
    3: 'How big the Human PRs are, counted in commits, and the average number of commits per PR.',
    4: 'How many Human PRs were merged and how many were not.',
    5: 'The Agent PRs by programming language, with how many were merged and how many were not.',
    6: 'How big the Agent PRs are, counted in commits, and the average number of commits per PR.',
    7: 'How many Agent PRs were merged and how many were not.',
    8: 'Agent and Human PRs side by side, for each programming language.',
    9: 'How many PRs we gave to RefactoringMiner, by language and by Agent or Human.',
    10: 'For Human PRs: the ten refactorings found most often in each language.',
    11: 'For Agent PRs: the ten refactorings found most often in each language.',
    12: 'For Agent and Human PRs together: the ten refactorings found most often in each language.',
    13: 'Which PRs each research question uses, and how many are Agent and how many Human.'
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
      var hero = el('section', 'hero'); hero.append(el('h1', '', 'RQ1: Refactoring Documentation'),
        el('p', '', 'How do the refactoring documentation patterns of AI coding agents differ from those of humans in terms of density, diversity and focus?')); box.append(hero);

      var S = {}; d.summary.forEach(function (r) { S[r.label + '|' + r.field] = r; });
      var A = function (f, all) { return S['pure_agent' + (all ? '' : ' (non-empty description only)') + '|' + f]; };
      var H = function (f, all) { return S['pure_human' + (all ? '' : ' (non-empty description only)') + '|' + f]; };
      var FIELDS = [['title', 'Title'], ['description', 'Description'], ['both', 'Title and description']];

      /* rq1-method */
      var how = dashCard('Method: how RQ1 is answered');
      var ul = el('ul', 'howlist');
      [['1. Select the PRs. ', 'Every Agent and Human PR that RefactoringMiner analysed and in which it found at least one refactoring (' + fmt(A('both', true).PRs) + ' Agent, ' + fmt(H('both', true).PRs) + ' Human). Each PR is used once (checked by PR id and by repository + number).'],
       ['2. Get the text. ', 'Title and description come from the AIDev dataset. Where one was empty, it was looked up on GitHub; a PR that still has no description is searched on its title only.'],
       ['3. Search the keywords. ', 'The 546 unique entries of the SAR keyword list are searched in the title, in the description, and in both together. A keyword matches where a word starts with it (“renam” finds renamed, renaming); phrases match as written; case is ignored.'],
       ['4. Count and compare. ', 'A PR counts once per keyword and field, however often the word appears. For each field we report the share of Agent and of Human PRs with at least one keyword, and which keywords are used most.']
      ].forEach(function (t) { var li = el('li', ''); li.append(el('strong', '', t[0]), document.createTextNode(t[1])); ul.append(li); });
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

      var c4 = dashCard('Download the script and the results');
      var all = el('a', 'btn primary', 'Download everything (zip)'); all.href = '/rq1.zip'; c4.append(all);
      dlSections(c4, d.files, '/rq1/'); box.append(c4);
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
      var hero = el('section', 'hero'); hero.append(el('h1', '', 'RQ2: Quality Attributes'),
        el('p', '', 'What quality attributes do AI coding agents and humans consider when describing refactoring?')); box.append(hero);

      var S = {}; d.summary.forEach(function (r) { S[r.group + '|' + r.who + '|' + r.field] = r; });
      var GROUPS = ['Internal Quality Attribute', 'External Quality Attribute', 'Code Smell'];
      var FIELDS = [['title', 'Title'], ['description', 'Description'], ['both', 'Title and description']];
      var g = function (grp, who, f) { return S[grp + '|' + who + '|' + f]; };

      /* rq2-method */
      var how = dashCard('Method: how RQ2 is answered');
      var ul = el('ul', 'howlist');
      [['1. Select the PRs and the text. ', 'The same PRs, and the same title and description, as RQ1 (' + fmt(g(GROUPS[0], 'Agent', 'both').PRs) + ' Agent, ' + fmt(g(GROUPS[0], 'Human', 'both').PRs) + ' Human PRs).'],
       ['2. Take the term list. ', 'The Specific SAR list, in three groups: internal quality attributes (12 entries), external quality attributes (32) and code smells (31). A cell with several terms counts once, under its first term; known misspellings are matched too and shown corrected.'],
       ['3. Search the terms. ', 'Each term is searched in the title, in the description, and in both together. A term matches where a word starts with it; phrases match as written; case is ignored.'],
       ['4. Count and compare. ', 'A PR counts once per entry and field, however often the term appears. For each group of terms we report the share of Agent and of Human PRs with at least one match, and which entries are used most.']
      ].forEach(function (t) { var li = el('li', ''); li.append(el('strong', '', t[0]), document.createTextNode(t[1])); ul.append(li); });
      how.append(ul); box.append(how);

      /* rq-cards */
      var kp = el('div', 'kpis');
      var X = function (w) { return g(GROUPS[1], w, 'both'); };
      [['Agent PRs searched', fmt(g(GROUPS[0], 'Agent', 'both').PRs), 'title and description'], ['Human PRs searched', fmt(g(GROUPS[0], 'Human', 'both').PRs), 'title and description'],
       ['Agent PRs with an external attribute', X('Agent').pct_with_match + '%', fmt(X('Agent').PRs_with_match) + ' of ' + fmt(X('Agent').PRs)],
       ['Human PRs with an external attribute', X('Human').pct_with_match + '%', fmt(X('Human').PRs_with_match) + ' of ' + fmt(X('Human').PRs)]].forEach(function (k) {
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

      var c4 = dashCard('Download the script and the results');
      var all = el('a', 'btn primary', 'Download everything (zip)'); all.href = '/rq2.zip'; c4.append(all);
      dlSections(c4, d.files, '/rq2/'); box.append(c4);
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
      var hero = el('section', 'hero'); hero.append(el('h1', '', 'RQ3: Refactoring Operations'),
        el('p', '', 'How do refactoring operations of AI coding agents differ from those of humans?')); box.append(hero);

      /* rq3-method */
      var how = dashCard('Method: how RQ3 is answered');
      var ul = el('ul', 'howlist');
      [['1. Select the PRs. ', 'The same Agent and Human PRs as RQ1 and RQ2 (analysed, with at least one detected refactoring), in seven languages: Java, Kotlin, Python, TypeScript, JavaScript, C and C++. PRs where RefactoringMiner failed are left out, not counted as zero. RQ3 does not use the PR text.'],
       ['2. Count the operations (A). ', 'Every detected refactoring is counted by type. For each language and group we list the ten most frequent operations; “Others” is everything else.'],
       ['3. Count per PR (B). ', 'We count the refactorings in each PR and report the mean, median and interquartile range, and refactorings per commit (total refactorings divided by total analysed commits).'],
       ['4. Compare Agent and Human (C, D). ', 'C is the difference in mean refactorings per PR (Agent minus Human) with a 95% bootstrap interval, computed after removing the top 1% of PRs and with counts capped at the 99th percentile. For groups under 100 PRs (Kotlin and C Human) the outlier column shows the range when each single PR is left out. D adds the number of distinct refactoring types per PR (diversity), which partly reflects volume.'],
       ['5. Check that the result holds (F, G). ', 'F compares equal numbers of Agent and Human PRs drawn at random within each language and PR-size quartile (supplementary). G compares PRs inside repositories that contain both groups, matched on repository, PR-size quartile and commit count. For F and G the 95% interval comes from a bootstrap that resamples whole repositories and repeats the draw or the matching each time. No interval is reported when fewer than 20 PRs per group are matched, fewer than 5 repositories contribute, or the bootstrap is degenerate; those rows show counts only.']
      ].forEach(function (t) { var li = el('li', ''); li.append(el('strong', '', t[0]), document.createTextNode(t[1])); ul.append(li); });
      how.append(ul); box.append(how);
      /* rq34-visuals */
      var ag3 = {}, hu3 = {}, nA3 = 0, nH3 = 0, allA3 = null, allH3 = null, mAll = {}, sw = { Agent: 0, Human: 0 };
      d.summary.forEach(function (x) {
        var isAll = /^all/i.test(x.language), isA = x.group === 'Agent';
        if (isAll) { if (isA) allA3 = Number(x.PRs); else allH3 = Number(x.PRs); if (x.mean_per_PR !== '' && x.mean_per_PR !== undefined) mAll[x.group] = Number(x.mean_per_PR); return; }
        if (LANGS.indexOf(x.language) < 0) return;
        sw[x.group] += Number(x.mean_per_PR) * Number(x.PRs);
        (isA ? ag3 : hu3)[x.language] = Number(x.mean_per_PR); if (isA) nA3 += Number(x.PRs); else nH3 += Number(x.PRs); });
      var kp3 = el('div', 'kpis');
      [['Agent PRs analysed', fmt(allA3 !== null ? allA3 : nA3), 'with at least one refactoring'], ['Human PRs analysed', fmt(allH3 !== null ? allH3 : nH3), 'with at least one refactoring'],
       ['Agent: refactorings per PR', (mAll.Agent !== undefined ? mAll.Agent : sw.Agent / (nA3 || 1)).toFixed(2), 'average, all languages'], ['Human: refactorings per PR', (mAll.Human !== undefined ? mAll.Human : sw.Human / (nH3 || 1)).toFixed(2), 'average, all languages']].forEach(function (k) {
        var c = el('div', 'kpi'); c.append(el('div', 'kl', k[0]), el('div', 'kv', k[1]), el('div', 'ks', k[2])); kp3.append(c); });
      box.append(kp3);
      var mx3 = Math.max.apply(null, LANGS.map(function (l) { return Math.max(ag3[l] || 0, hu3[l] || 0); }));
      var cv3 = dashCard('Refactorings per PR', 'Average number of detected refactorings in a PR, by language');
      cv3.append(legendKey());
      cv3.append(bars(LANGS.map(function (l) { return { label: l, a: ag3[l], b: hu3[l] }; }), { max: mx3, fmt: function (v) { return v.toFixed(2); } }));
      box.append(cv3);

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

      var c4 = dashCard('Download the script and the results');
      var all = el('a', 'btn primary', 'Download everything (zip)'); all.href = '/rq3.zip'; c4.append(all);
      dlSections(c4, d.files, '/rq3/'); box.append(c4);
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
      var hero = el('section', 'hero'); hero.append(el('h1', '', 'RQ4: Code Review Effort'),
        el('p', '', 'How do agentic refactoring reviews compare to humans’ refactoring reviews in terms of code review effort?')); box.append(hero);

      /* rq4-method */
      var how = dashCard('Method: how RQ4 is answered');
      var ul = el('ul', 'howlist');
      var nA = T.length ? Number(T[0]['Agent n']) : 0, nH = T.length ? Number(T[0]['Human n']) : 0, miss = 7107 - nA - nH;
      [['1. Select the PRs. ', 'The merged Agent and Human PRs among those with at least one detected refactoring (7,107 PRs: 6,188 Agent, 919 Human). ' + (miss > 0 ? fmt(miss) + ' of them have no usable GitHub data and are left out, so the table uses ' + fmt(nA) + ' Agent and ' + fmt(nH) + ' Human PRs.' : '')],
       ['2. Collect the review data. ', 'For every PR we read from GitHub its size, commits, reviews, comments and review requests.'],
       ['3. Compute ten effort measures. ', 'Time to close (merged minus created, in hours); description length (characters); code churn (additions plus deletions); review iterations (number of reviews); total comments (general plus inline review comments); reviewer responsiveness (average hours from a review request, or from the PR creation, to each review; only PRs with at least one review); and the size measures (additions, deletions, changed files, commits).'],
       ['4. Compare Agent and Human. ', 'For each measure we show the distribution (minimum, quartiles, mean, maximum) and test the difference with a Mann–Whitney U test (two-sided). Cliff’s delta gives the size of the difference: positive means Agent values are larger; negligible below 0.147, small below 0.33, medium below 0.474, large from 0.474.']
      ].forEach(function (t) { var li = el('li', ''); li.append(el('strong', '', t[0]), document.createTextNode(t[1])); ul.append(li); });
      how.append(ul); box.append(how);

      if (T.length) {
        var kp = el('div', 'kpis');
        [['Agent PRs', fmt(Number(T[0]['Agent n'])), 'merged, in the table'], ['Human PRs', fmt(Number(T[0]['Human n'])), 'merged, in the table'],
         ['Agent: ' + T[0].Metric.replace(/_/g, ' ').toLowerCase(), Number(T[0]['Agent Median']).toLocaleString('en-US', { maximumFractionDigits: 2 }), 'median per PR'],
         ['Human: ' + T[0].Metric.replace(/_/g, ' ').toLowerCase(), Number(T[0]['Human Median']).toLocaleString('en-US', { maximumFractionDigits: 2 }), 'median per PR']].forEach(function (k) {
          var c = el('div', 'kpi'); c.append(el('div', 'kl', k[0]), el('div', 'kv', k[1]), el('div', 'ks', k[2])); kp.append(c); });
        box.append(kp);
      }
      if (T.length) {
        var cv4 = dashCard('Review effort: the median of each measure', 'Agent PRs against Human PRs. Each pair is drawn to the larger of the two, so only the two bars of one measure are comparable.');
        cv4.append(legendKey());
        cv4.append(bars(T.map(function (m) { var a = Number(m['Agent Median']), h = Number(m['Human Median']); return { label: m.Metric.replace(/_/g, ' '), a: a, b: h, max: Math.max(a, h) || 1 }; }),
                        { fmt: function (v) { return Number.isInteger(v) ? v.toLocaleString('en-US') : v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); } }));
        box.append(cv4);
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
        tr.append(el('td', '', r.Metric + ''));
        ['Agent', 'Human'].forEach(function (g) { Q.forEach(function (q, i) { tr.append(el('td', 'num' + (i === 0 ? ' kwd' : ''), num(r[g + ' ' + q]))); }); });
        tr.append(el('td', 'num kwd', pv(r['P-value'])), el('td', 'num', sg(r.Cliffs_delta)), el('td', '', r.Magnitude));
        tb.append(tr); });
      wrap.append(tb); c1.append(wrap);
      box.append(c1);

      var open = el('a', 'btn', 'Open the RQ4 table as a web page'); open.href = '/rq4/rq4_table.html?view=1'; open.target = '_blank'; open.rel = 'noopener'; box.append(open);

      var c4 = dashCard('Download the scripts and the results');
      var all = el('a', 'btn primary', 'Download everything (zip)'); all.href = '/rq4.zip'; c4.append(all);
      dlSections(c4, d.files, '/rq4/'); box.append(c4);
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
    fetch('/api/downloads').then(function (r) { return r.json(); }).then(function (d) {
      box.dataset.loaded = '1';
      if (!d.available) { box.replaceChildren(el('div', 'empty', 'The database files are not on this server yet.')); return; }
      /* db-sections */
      var c = dashCard('SQLite downloads', 'Pick the file that matches what you want to study.');
      function drow(f) {
        var row = el('div', 'dlrow'), info = el('div', 'dlinfo');
        var nm = el('div', 'dlname'); nm.append(el('strong', '', f.title), ' ', el('span', 'dlcount', fmt(f.prs) + ' PRs'));
        info.append(nm, el('div', 'dldesc', f.description),
          el('div', 'dldesc', fmt(f.refactorings) + ' refactorings' + (f.key === 'full' || f.key === 'analysed' || f.key.indexOf('rq') === 0 ? ' · Agent ' + fmt(f.agent_prs) + ' · Human ' + fmt(f.human_prs) : '') + ' · ' + f.file));
        var right = el('div', 'dlright'); right.append(el('span', 'dlsize', size(f.size_gz)));
        var a = el('a', 'btn primary', 'Download'); a.href = '/download/' + encodeURIComponent(f.file); a.setAttribute('download', f.file); right.append(a);
        row.append(info, right); return row; }
      var GRP = [
        ['Everything', 'Start here if you want the whole dataset: every PR with its refactorings, to explore or build your own analysis.', function (f) { return f.key === 'full'; }],
        ['Analysed PRs', 'Only the PRs that RefactoringMiner analysed successfully: the clean base for any refactoring analysis.', function (f) { return f.key === 'analysed'; }],
        ['By research question', 'The exact PRs behind each research question, so you can reproduce its tables. Smaller and faster to open.', function (f) { return f.key.indexOf('rq') === 0; }]
      ];
      var used = {};
      GRP.forEach(function (g) {
        var fl = d.files.filter(function (f) { if (used[f.key] || !g[2](f)) return false; used[f.key] = 1; return true; });
        if (!fl.length) return;
        c.append(el('div', 'dlhead', g[0]), el('div', 'dlcap', g[1]));
        var list = el('div', 'dllist'); fl.forEach(function (f) { list.append(drow(f)); }); c.append(list); });
      var rest = d.files.filter(function (f) { return !used[f.key]; });
      if (rest.length) { c.append(el('div', 'dlhead', 'Other files')); var l2 = el('div', 'dllist'); rest.forEach(function (f) { l2.append(drow(f)); }); c.append(l2); }
      box.replaceChildren(c);
      /* dbpage */
      (function () {
      function buildReproduce(goScripts) {
              var r = dashCard('Reproduce the analyses', 'Rebuild the study from the public dataset, one step at a time. Each step names the file to run, what it needs and what it gives.');
              function code(txt) {
                var w = el('div', 'rpcode'), pre = el('pre', '', txt), b = el('button', 'btn rpcopy', 'Copy');
                b.onclick = function () { (navigator.clipboard ? navigator.clipboard.writeText(txt) : Promise.reject()).then(function () { b.textContent = 'Copied'; setTimeout(function () { b.textContent = 'Copy'; }, 1500); }, function () {}); };
                w.append(pre, b); return w; }
              function rich(t) { var sp = el('span', 'rpval'); t.split('`').forEach(function (x, n) { if (n % 2) sp.append(el('code', 'rpfile', x)); else if (x) sp.append(document.createTextNode(x)); }); return sp; }
              function row(label, t) { var d = el('div', 'rprow'); d.append(el('span', 'rplab ' + label.toLowerCase(), label), rich(t)); return d; }
              function card(n, title, run, needs, gives, cmd, dls) {
                var c = el('div', 'rpcard'), h = el('div', 'rphead');
                h.append(el('span', 'rpnum', String(n)), el('strong', '', title)); c.append(h, row('Run', run), row('Needs', needs), row('Gives', gives));
                if (dls) { var dd = el('div', 'rpdl'); dls.forEach(function (f) { var a = el('a', 'btn', f); a.href = '/reproduce/' + f; a.setAttribute('download', f); dd.append(a); }); c.append(dd); }
                if (cmd) { var dt = el('details', 'rpdet'); dt.append(el('summary', '', 'Show the command'), code(cmd)); c.append(dt); }
                return c; }
              var top = el('div', 'rpdl'), g = el('a', 'btn', 'Download the guide (REPRODUCE.md)'); g.href = '/code/REPRODUCE.md'; g.setAttribute('download', 'REPRODUCE.md'); top.append(g);
              var gs = el('button', 'btn', 'Get the scripts'); gs.onclick = function () { goScripts(); }; top.append(gs); r.append(top);
              r.append(el('div', 'rpnote', 'Short on time? Download a database in Downloads and start at step 6. Run every command from ~/aidev-v6 (unzip the scripts there).'));

              r.append(el('div', 'dlhead', 'Steps 1 to 5: build the database'));
              r.append(card(1, 'Get the main dataset', 'Download from Hugging Face, `hao-li/AIDev`', 'Nothing', '`all_pull_request.parquet`, `human_pull_request.parquet`, `pr_commits.parquet` (939,409 PRs)'));
              r.append(el('div', 'rparrow', '↓'));
              r.append(card(2, 'Classify every PR as Agent, Human, Hybrid or Unclassified', '`labels/scripts/run_labels.sh`', 'the 3 parquet files from step 1, GitHub tokens (`~/.gh_tokens`)', '`v3_classified_merge.csv` (one label per PR), `v3_rm_commits.csv.gz` (commits to analyse)', 'cd labels/scripts\nV=~/aidev-v3-data N=9 W=~/labels_work bash run_labels.sh'));
              r.append(el('div', 'rparrow', '↓'));
              r.append(card(3, 'Select the PRs for RefactoringMiner', '`tools/build_snapshot.py`', 'the two files from step 2', '`refminer_v3.db` with 40,431 selected PRs (36,062 Agent, 4,369 Human)', 'python3 tools/build_snapshot.py --labels ~/labels_work/v3_classified_merge.csv \\\n  --rm-commits ~/labels_work/v3_rm_commits.csv.gz \\\n  --db pipeline/data/refminer_v3.db --out ~/labels_work/snapshot'));
              r.append(el('div', 'rparrow', '↓'));
              r.append(card(4, 'Run RefactoringMiner 3.1.6 on every selected commit', '`pipeline/2_setup_refminer.sh` once, then `pipeline/run_refminer.sbatch` (it runs `3_run_refminer.py`)', '`refminer_v3.db` from step 3, Java 17 or newer, git', 'one result file per PR in `pipeline/data/raw/`', 'cd pipeline && bash 2_setup_refminer.sh\nsbatch run_refminer.sbatch          # 10 shards, resumable\nsbatch run_refminer_rerun.sbatch    # PRs that timed out, no limits\n# what runs for every commit:\nRefactoringMiner -c <clone folder> <commit sha> -json <output>.json'));
              r.append(el('div', 'rparrow', '↓'));
              r.append(card(5, 'Load the results into the database', '`pipeline/4_build_db.py`', 'the result files from step 4', '`refminer_v3.db` filled: 40,239 analysed (99.53%), 192 errors. This is the database in the Downloads tab.', 'cd pipeline && python3 4_build_db.py'));

              r.append(el('div', 'dlhead', 'Step 6: use the database'));
              r.append(el('div', 'dlcap', 'Each can be run on its own. Run 6d (authorship check) before 6e and 6f: it makes the Human list of 1,141 PRs.'));
              var grid = el('div', 'rpgrid');
              grid.append(card('6a', 'Statistics tables', '`tools/build_tables.py`', '`refminer_v3.db`', '`table_01` to `table_12` (CSV)', 'python3 tools/build_tables.py --db pipeline/data/refminer_v3.db --out ~/tables'));
              grid.append(card('6b', 'RQ1 keywords', '`rq1/rq1_run_all.py`', '`refminer_v3.db`, the parquet files, the released `rq1_analysed_prs.csv` and `rq1_filled_text.csv`', '`rq1_summary.csv`, `rq1_keyword_hits.csv`, `rq1_keyword_table.html`', 'python3 rq1/rq1_run_all.py --db pipeline/data/refminer_v3.db --v3 ~/aidev-v3-data --out rq1/out --no-github'));
              grid.append(card('6c', 'RQ2 quality and smells', '`rq2/rq2_run_all.py`', 'the folder `rq1/out` from RQ1', '`rq2_keyword_table.html` and the CSV tables', 'python3 rq2/rq2_run_all.py --v3 ~/aidev-v3-data --rq1 rq1/out --out rq2/out'));
              grid.append(card('6d', 'Authorship check', '`rq3/authorship_check.py`', '`refminer_v3.db`', '`human_1141_ids.csv` (1,141 PRs), `excluded_326.csv` (with the reason)', 'python3 rq3/authorship_check.py --db pipeline/data/refminer_v3.db --out ~/authorship'));
              grid.append(card('6e', 'RQ3 refactoring operations', '`rq3/rq3_run_all.py`', '`refminer_v3.db`, `human_1141_ids.csv`, PR sizes from GitHub (`rq4_fetch`, `rq3_size`; fetch with `rq3_size_fetch.sbatch`)', '`rq3_tables.html`, `rq3_pr_counts.csv`, tables A to G (CSV)', 'python3 rq3/rq3_run_all.py --db pipeline/data/refminer_v3.db --v3 ~/aidev-v3-data \\\n  --human-ids ~/authorship/human_1141_ids.csv \\\n  --size-dirs rq4/rq4_fetch,rq3/rq3_size --out rq3/out'));
              grid.append(card('6f', 'RQ4 review effort', '`rq4/rq4_run_all.py`', '`refminer_v3.db`, `human_1141_ids.csv`, GitHub data from `rq4_fetch.sbatch`, `rq4_fetch2.sbatch`, `rq4_fetch3.sbatch` (run in that order)', '`rq4_table.csv`, `rq4_pr_metrics.csv` and the churn, per-agent and no-review tables', 'cd rq4\nsbatch --export=ALL,N=16 rq4_fetch.sbatch\nsbatch --export=ALL,N=16 rq4_fetch2.sbatch\nsbatch --export=ALL,N=16 rq4_fetch3.sbatch\npython3 rq4_run_all.py --db ../pipeline/data/refminer_v3.db --v3 ~/aidev-v3-data \\\n  --fetched rq4_fetch --events rq4_events --authors rq4_fetch3 \\\n  --human-ids ~/authorship/human_1141_ids.csv --out out'));
              r.append(grid);
              r.append(el('div', 'rpnote', 'Versions used: Python 3.9.18 \u00b7 numpy 2.0.2 \u00b7 pandas 2.3.3 \u00b7 pyarrow 21.0.0 \u00b7 scipy 1.13.1 \u00b7 SQLite 3.34.1 \u00b7 git 2.43.0 \u00b7 Java 23 \u00b7 RefactoringMiner 3.1.6'));
              return r; }

      function buildScripts() {
              var CAT = {"steps": [["c", "Classify the PRs", "How every PR became Agent, Human, Hybrid or Unclassified"], ["s", "Select the PRs", "The PRs RefactoringMiner analyses"], ["r", "Run RefactoringMiner", "Finds the refactorings in every selected commit"], ["1", "RQ1", "Refactoring keywords in titles and descriptions"], ["2", "RQ2", "Quality attributes and code smells"], ["a", "Authorship check", "Run before RQ3 and RQ4"], ["3", "RQ3", "Refactoring operations"], ["4", "RQ4", "Code review effort"]], "scripts": [["c", "labels/scripts/run_labels.sh", "M", "Runs the whole classification in order. Start here.", ""], ["c", "labels/scripts/classify.py", "M", "The rules: Agent, Human, Hybrid or Unclassified.", ""], ["s", "tools/build_snapshot.py", "M", "Selects the PRs and builds the database.", ""], ["r", "pipeline/3_run_refminer.py", "M", "Clones each repository and runs RefactoringMiner on every commit.", ""], ["1", "rq1/rq1_run_all.py", "M", "Counts refactoring keywords in titles and descriptions.", ""], ["2", "rq2/rq2_run_all.py", "M", "Finds quality attributes and code smells in the text.", ""], ["a", "rq3/authorship_check.py", "M", "Makes the list of 1,141 Human PRs used by RQ3 and RQ4.", ""], ["3", "rq3/rq3_run_all.py", "M", "Compares refactoring operations per PR and per commit.", ""], ["4", "rq4/rq4_run_all.py", "M", "Computes the review-effort measures and statistics.", ""]]};
              var r = dashCard('Scripts', 'The main script of each step, in the order they run. The zip holds these plus the small helper files they call. Unzip it to ~/aidev-v6.');
              var top = el('div', 'rpdl'), g = el('a', 'btn primary', 'Download the code (aidev-v3-code.zip)'); g.href = '/code/aidev-v3-code.zip'; g.setAttribute('download', 'aidev-v3-code.zip'); top.append(g); r.append(top);
              var wrap = el('div', 'scwrap'); r.append(wrap);
              function draw() {
                var tb = el('table', 'sctable'), th = el('thead'), hr = el('tr');
                ['Script', 'What it does', ''].forEach(function (h) { hr.append(el('th', '', h)); }); th.append(hr); tb.append(th);
                var body = el('tbody');
                CAT.steps.forEach(function (st) {
                  var rows = CAT.scripts.filter(function (x) { return x[0] === st[0] && true; });
                  if (!rows.length) return;
                  var h = el('tr', 'scgroup'), td = el('td'); td.colSpan = 3; td.append(el('strong', '', st[1]), document.createTextNode(' · ' + st[2])); h.append(td); body.append(h);
                  rows.forEach(function (x) {
                    var tr = el('tr'), c2 = el('td'), c3 = el('td', 'scdl'), many = / to /.test(x[1]), href = many ? '/code/sql_tables.zip' : '/code/files/' + x[1], fn = many ? 'sql_tables.zip' : x[1].split('/').pop();
                    c2.append(el('code', 'rpfile', x[1]));
                    if (x[2] === 'O') c2.append(el('span', 'scopt', 'optional'));
                    var a = el('a', 'btn', many ? 'Download all 12 (zip)' : 'Download'); a.href = href; a.setAttribute('download', fn); c3.append(a);
                    tr.append(c2, el('td', '', x[3]), c3); body.append(tr); }); });
                tb.append(body); wrap.replaceChildren(tb); }
              draw();
              r.append(el('div', 'rpnote', 'Needs Python 3.9 with numpy, pandas, pyarrow and scipy. GitHub steps need tokens in ~/.gh_tokens. RefactoringMiner needs Java and, for the full run, a Slurm cluster.'));
              return r; }
      
        var panels = [], tabs = [];
        function show(i) { panels.forEach(function (p, n) { p.hidden = n !== i; tabs[n].classList.toggle('on', n === i); tabs[n].setAttribute('aria-selected', n === i ? 'true' : 'false'); }); }
        var nav = el('div', 'dbnav'); nav.setAttribute('role', 'tablist');
        var repro = buildReproduce(function () { show(2); window.scrollTo({ top: 0 }); }), scripts = buildScripts();
        [['Downloads', c], ['Reproduce', repro], ['Scripts', scripts]].forEach(function (x, n) {
          var b = el('button', 'dbtab', x[0]); b.type = 'button'; b.setAttribute('role', 'tab'); b.onclick = function () { show(n); }; nav.append(b); tabs.push(b); panels.push(x[1]); });
        box.replaceChildren.apply(box, [nav].concat(panels)); show(0);
      })(); /* /dbpage */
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
  ['Extract Method', 'Rename Method', 'Move Class', 'Inline Method', 'Extract Variable', 'Pull Up Method'].forEach(function (t) {
    var c = el('button', 'chip', t); c.type = 'button'; c.onclick = function () { $('#q').value = t; state.offset = 0; run(); }; $('#chips').append(c); });
  ['#view-stats', '#view-research', '#view-database'].forEach(function (s) {          // the other pages fill in after a fetch: animate what appears
    var n = $(s), t = null; if (!n) return;
    new MutationObserver(function () { clearTimeout(t); t = setTimeout(function () { liven(n); }, 60); }).observe(n, { childList: true, subtree: true }); });
  window.addEventListener('hashchange', view);
  view();
})();
