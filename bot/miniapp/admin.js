/* TTA Yordamchi Mini App — Admin → Server, Loglar va Sozlamalar (v1.23, faqat bot egasi). API: bot/adminapi.py
   app.js uni window.TTAAdmin(App) bilan ulaydi. Ekranlar: #admin/server, #admin/logs, #admin/env va #admin/env-<guruh>;
   tugma amallari (srv-*, log-*, env-*), formalar va tumblerlar shu yerda.
   Yangilanish va oldingi versiyaga qaytish shu ilovaning o'zida tasdiqlanadi; maxfiy sozlamalar (kalit, token) serverdan
   hech qachon kelmaydi — faqat «o'rnatilgan …abcd» va yangi qiymat kiritish maydoni. */
(function () {
  'use strict';
  const MONTHS = ['yan', 'fev', 'mar', 'apr', 'may', 'iyn', 'iyl', 'avg', 'sen', 'okt', 'noy', 'dek'];
  const WAIT_MAX = 240;  // qayta ishga tushishni shuncha soniya kutamiz (kutubxona o'rnatilsa 1–2 daqiqa)
  const LEVELS = [['all', 'Hammasi'], ['warn', 'Ogohlantirish'], ['error', 'Xatolar']];

  window.TTAAdmin = function (A) {
    const { api, esc, row, chev, emptyState, skeleton, openSheet, closeSheet, toast, notify, guard, state, rerender, seq } = A;
    const icon = window.icon;
    const $screen = document.getElementById('screen');
    const cache = { level: 'warn', query: '' };

    // ---------------------------------------------------------- yordamchilar
    const pad = (n) => String(n).padStart(2, '0');
    const unit = (v, name) => (v >= 100 ? Math.round(v) : v.toFixed(1)) + ' ' + name;  // «252 GB», «27.7 GB»
    const bytes = (n) => n == null ? '?' : n >= 1073741824 ? unit(n / 1073741824, 'GB')
      : n >= 1048576 ? unit(n / 1048576, 'MB') : Math.max(1, Math.round(n / 1024)) + ' KB';
    function parts(s) {
      s = Math.max(0, Math.floor(s));
      return [Math.floor(s / 86400), Math.floor(s % 86400 / 3600), Math.floor(s % 3600 / 60), s % 60];
    }
    function dur(s) {  // «3 kun 4 soat»
      const [d, h, m, sec] = parts(s);
      if (d) return d + ' kun' + (h ? ' ' + h + ' soat' : '');
      if (h) return h + ' soat' + (m ? ' ' + m + ' daq' : '');
      return m ? m + ' daq' : sec + ' soniya';
    }
    function durShort(s) {  // plitka uchun: eng katta birlik va qoldig'i — [«3 kun», «4 soat»]
      const [d, h, m, sec] = parts(s);
      return d ? [d + ' kun', h ? h + ' soat' : ''] : h ? [h + ' soat', m ? m + ' daq' : ''] : m ? [m + ' daq', ''] : [sec + ' s', 'hozirgina'];
    }
    function when(iso, withTime) {
      const d = new Date(String(iso || '').replace(' ', 'T'));
      if (!iso || isNaN(d)) return iso || '';
      return d.getDate() + '-' + MONTHS[d.getMonth()] + (withTime ? ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes()) : '');
    }
    const back = (label) => '<button class="back" data-action="back">' + icon('chevronLeft') + label + '</button>';
    const tile = (k, v, s) => '<div class="stat-tile"><div class="k">' + esc(k) + '</div><div class="v">' + esc(v) + '</div>' +
      (s ? '<div class="s">' + esc(s) + '</div>' : '') + '</div>';
    function pendingCallout(names) {
      if (!names || !names.length) return '';
      return '<div class="callout warn">' + icon('refresh') + '<div><b>' + names.length + ' ta sozlama kuchga kirmagan</b> — ' + esc(names.join(', ')) +
        '. Bot qayta ishga tushgach ishlaydi.<div class="callout-actions"><button class="btn small" data-action="srv-restart">' + icon('power') +
        'Qayta ishga tushirish</button></div></div></div>';
    }

    // ---------------------------------------------------------- SERVER
    async function renderServer(live) {
      $screen.innerHTML = back('Admin') + '<div class="title">Server</div>' + skeleton(5);
      const d = await api('api/admin/server');
      if (!live()) return;
      cache.server = d;
      const g = d.github, b = d.backup, v = d.versions || [], L = d.logs;
      let html = back('Admin') + '<div class="title">Server<small>v' + esc(d.version) + ' · ' + when(d.started_at, true) + ' dan ishlayapti</small></div>' +
        pendingCallout(d.pending);
      if (d.staged) {
        html += '<div class="callout">' + icon('download') + '<div><b>' + stagedTitle(d.staged) + '</b> — tasdig\'ingizni kutyapti.' +
          '<div class="callout-actions"><button class="btn small" data-action="srv-staged">Ko\'rish</button></div></div></div>';
      }
      const up = durShort(d.uptime);
      html += '<div class="stats" style="margin-top:12px">' + tile('Ishlayapti', up[0], up[1]) +
        tile('Baza', bytes(d.db_size), 'data: ' + bytes(d.data_size)) +
        tile('Bo\'sh disk', bytes(d.disk_free), 'jami ' + bytes(d.disk_total)) + '</div>';
      html += '<div class="section"><div class="section-h">Yangilanish</div><div class="group">' +
        (g ? row('admin', 'download', 'GitHub\'dan yangilash' + (g.newer ? '<span class="badge ok">v' + esc(g.newer) + ' bor</span>' : ''),
          esc(g.repo) + ' · ' + esc(g.branch) + (g.check ? ' · har kuni tekshiriladi' : ''), chev(), 'srv-update', 'data-wrap')
          : row('admin', 'download', 'GitHub\'dan yangilash', 'o\'chiq — chatda /yangilash bilan .zip yuboriladi', '', 'none')) +
        (v.length ? row('history', 'rotate', 'Oldingi versiyaga qaytish', 'v' + esc(v[0].version) + (v[0].created_at ? ' · ' + when(v[0].created_at, true) + ' da saqlangan' : '') +
          (v.length > 1 ? ' · yana ' + (v.length - 1) + ' ta' : ''), chev(), 'srv-restore', 'data-wrap')
          : row('history', 'rotate', 'Oldingi versiya yo\'q', 'zaxira birinchi yangilanishda paydo bo\'ladi', '', 'none')) +
        '</div><p class="note">Yangilanish shu yerda tasdiqlanadi. Yangi versiya ishga tushmasa, eskisi o\'zi tiklanadi.</p></div>';
      html += '<div class="section"><div class="section-h">Zaxira</div><div class="group">' +
        row('backup', 'database', 'Baza zaxirasi', (b.label ? esc(b.label) + ' chatga keladi' : 'avtomatik zaxira o\'chiq') +
          (b.last ? ' · oxirgisi ' + when(b.last + 'T00:00:00') : ''), '<span class="value">hozir olish</span>' + chev(), 'backup', 'data-wrap') +
        '</div></div>';
      html += '<div class="section"><div class="section-h">Xizmat</div><div class="group">' +
        row('logs', 'terminal', 'Loglar' + (L && L.errors ? '<span class="badge bad">' + L.errors + ' xato</span>' : ''),
          L ? 'so\'nggi 24 soatda ' + L.warnings + ' ta ogohlantirish, ' + L.errors + ' ta xato' : 'bufer ulanmagan', chev(), 'srv-go', 'data-to="admin/logs" data-wrap') +
        row('settings', 'sliders', 'Sozlamalar', d.pending.length ? d.pending.length + ' tasi kuchga kirmagan' : 'modellar, kredit, zaxira, ulanishlar', chev(), 'srv-go', 'data-to="admin/env"') +
        '<button class="row danger" data-action="srv-restart"><span class="tile cost">' + icon('power') + '</span><span class="body"><div class="label">Qayta ishga tushirish</div>' +
        '<div class="sub">' + (d.busy ? 'hozir ' + d.busy + ' ta javob yozilmoqda' : '10–30 soniya; hamma narsa saqlanadi') + '</div></span></button>' +
        '</div></div>';
      html += '<p class="note">Python ' + esc(d.python) + (d.memory ? ' · xotira ' + bytes(d.memory) : '') + ' · vaqt zonasi ' + esc(d.timezone) + '</p>' +
        (d.libraries.length ? '<p class="note">⚠️ Kutubxonalar yo\'q: ' + esc(d.libraries.join(', ')) + ' — fayl yaratish ishlamaydi.</p>' : '');
      $screen.innerHTML = html;
    }

    function stagedTitle(s) {
      return (s.restore ? 'Oldingi versiyaga qaytish' : 'Yangilanish') + ': v' + esc(s.current) + ' → v' + esc(s.version);
    }
    function updateSheet(s) {
      cache.staged = s;
      const facts = [];
      if (s.source) facts.push(esc(s.source));
      if (s.same) facts.push('Bu versiya allaqachon o\'rnatilgan — qayta o\'rnatiladi.');
      if (s.older) facts.push('⚠️ Bu versiya hozirgisidan eski.');
      if (s.requirements) facts.push('Yangi kutubxonalar o\'rnatiladi — 1–2 daqiqa qo\'shimcha.');
      const more = s.changed_total > s.changed.length ? '\n… va yana ' + (s.changed_total - s.changed.length) + ' ta' : '';
      const changed = s.changed_total ? '<div class="section"><div class="section-h">O\'zgaradigan fayllar · ' + s.changed_total + ' ta</div><div class="group">' +
        '<div class="pre-text mono">' + esc(s.changed.join('\n') + more) + '</div></div></div>' : (s.restore ? '' : '<p class="note">Fayllar hozirgi versiya bilan bir xil.</p>');
      openSheet('<h3 class="sheet-title">' + stagedTitle(s) + '</h3>' + (facts.length ? '<p class="sheet-sub">' + facts.join('<br>') + '</p>' : '') +
        (s.notes ? '<div class="group"><div class="pre-text">' + esc(s.notes) + '</div></div>' : '') + changed +
        '<p class="note">Bot 10–30 soniyaga qayta ishga tushadi. Yangi versiya ishga tushmasa, eskisi o\'zi tiklanadi.</p>' +
        '<div class="btn-row"><button class="btn" data-action="srv-apply">' + icon(s.restore ? 'rotate' : 'download') + (s.restore ? 'Qaytish' : 'O\'rnatish') + '</button>' +
        '<button class="btn ghost" data-action="srv-cancel">Bekor</button></div>');
    }
    function checkSheet(c) {  // yangi versiya yo'q: xabar va «baribir o'rnatish»
      openSheet('<h3 class="sheet-title">' + (c.same ? 'Eng so\'nggi versiyadasiz' : 'Yangi versiya yo\'q') + '</h3>' +
        '<p class="sheet-sub">' + (c.same ? 'Hozirgi versiya: v' + esc(c.current) + '.' : 'GitHub\'dagi versiya (v' + esc(c.latest) + ') hozirgi v' + esc(c.current) + ' dan eski.') +
        '<br>' + esc(c.label) + '</p>' +
        '<div class="btn-row"><button class="btn secondary" data-action="srv-stage">' + icon('download') + (c.same ? 'Qayta o\'rnatish' : 'Baribir o\'rnatish') + '</button>' +
        '<button class="btn ghost" data-action="srv-close">Yopish</button></div>' +
        '<p class="note">Qayta o\'rnatish — versiya raqami o\'zgarmagan tuzatishlarni olish uchun.</p>');
    }
    function restartSheet(busy) {
      const pending = (cache.server && cache.server.pending) || cache.pending || [];
      openSheet('<h3 class="sheet-title">Botni qayta ishga tushirish</h3><p class="sheet-sub">Bot 10–30 soniya javob bermaydi. Suhbatlar, fayllar va sozlamalar saqlanadi.' +
        (pending.length ? '<br>Kuchga kiradi: ' + esc(pending.join(', ')) : '') +
        (busy ? '<br>⚠️ Hozir ' + busy + ' ta javob yozilmoqda — ular to\'xtatiladi.' : '') + '</p>' +
        '<div class="btn-row"><button class="btn' + (busy ? ' danger' : '') + '" data-action="srv-restart-go"' + (busy ? ' data-force="1"' : '') + '>' + icon('power') +
        (busy ? 'Baribir qayta ishga tushirish' : 'Qayta ishga tushirish') + '</button><button class="btn ghost" data-action="srv-close">Bekor</button></div>');
    }

    // Bot qaytishini kutish: /health dagi «boot» (jarayon ishga tushgan vaqt) o'zgarsa — tayyor.
    // expect — o'rnatilayotgan versiya: bot boshqa versiya bilan qaytsa, yangisi ishga tushmagan (eskisi tiklangan)
    function waitRestart(boot, title, expect) {
      closeSheet(true);
      const mine = seq();
      const started = Date.now();
      const version = state.me && state.me.version;
      $screen.innerHTML = '<div class="wait"><div class="spinner" aria-hidden="true"></div><b>' + esc(title || 'Bot qayta ishga tushmoqda…') + '</b>' +
        '<p id="wait-note">Odatda 10–30 soniya. Ilovani yopmang — tayyor bo\'lgach ekran o\'zi yangilanadi.</p></div>';
      const tick = async () => {
        if (seq() !== mine) return;  // boshqa ekranga o'tilgan
        let health = null;
        try {
          const res = await fetch('health', { cache: 'no-store' });
          if (res.ok) health = await res.json();
        } catch (e) { health = null; }
        if (seq() !== mine) return;
        if (health && health.boot && health.boot !== boot) {
          state.me = null;  // versiya va sozlamalar qayta olinadi
          if (expect && health.version !== expect) {
            notify('error');
            $screen.innerHTML = emptyState('alert', 'v' + expect + ' ishga tushmadi', 'Oldingi versiya (v' + (health.version || '?') + ') o\'zi tiklandi — bot ishlayapti. Sababi chatga yozildi.') +
              '<div class="btn-row"><button class="btn secondary" data-action="srv-recheck">Server ekraniga qaytish</button></div>';
            return;
          }
          notify('success');
          if (health.version && version && health.version !== version) { location.reload(); return; }  // yangi versiya — yangi fayllar
          toast('Bot qayta ishga tushdi');
          rerender();
          return;
        }
        const sec = Math.round((Date.now() - started) / 1000);
        if (sec > WAIT_MAX) {
          $screen.innerHTML = emptyState('alert', 'Bot hali qaytmadi', 'Bir necha daqiqadan keyin qayta tekshiring. Yangilanish ishga tushmagan bo\'lsa, eski versiya o\'zi tiklanadi va chatga yoziladi.') +
            '<div class="btn-row"><button class="btn secondary" data-action="srv-recheck">' + icon('refresh') + 'Qayta tekshirish</button></div>';
          return;
        }
        const note = document.getElementById('wait-note');
        if (note && sec >= 40) note.textContent = sec + ' soniya o\'tdi. Yangi kutubxonalar o\'rnatilayotgan bo\'lsa, 1–2 daqiqa ketadi.';
        setTimeout(tick, 2000);
      };
      setTimeout(tick, 2500);
    }

    // ---------------------------------------------------------- LOGLAR
    function logTime(iso) {
      const today = new Date();
      const d = new Date(iso);
      const clock = pad(d.getHours()) + ':' + pad(d.getMinutes()) + ':' + pad(d.getSeconds());
      return d.toDateString() === today.toDateString() ? clock : d.getDate() + '-' + MONTHS[d.getMonth()] + ' ' + clock.slice(0, 5);
    }
    function brief(text) {  // ro'yxatda: birinchi qator va (xato izi bo'lsa) oxirgi qator — xatoning o'zi
      const lines = String(text).split('\n').filter((x) => x.trim());
      return lines.length > 1 ? lines[0] + '\n↳ ' + lines[lines.length - 1].trim() : (lines[0] || '');
    }
    function logRows(items) {
      let html = '', wasOld = false;
      items.slice().reverse().forEach((e, i) => {  // yangisi tepada
        if (e.old && !wasOld) html += '<div class="log-sep">' + (i ? 'bot qayta ishga tushgan — ' : '') + 'oldingi ishga tushirishdagi yozuvlar</div>';
        wasOld = e.old;
        html += '<button class="logrow ' + esc(e.level) + (e.old ? ' old' : '') + '" data-action="log-open" data-id="' + e.id + '"><span class="lt">' + esc(logTime(e.time)) + '</span>' +
          '<span class="lb"><span class="ln">' + esc(e.name) + '</span><span class="lm">' + esc(brief(e.text)) + '</span></span></button>';
      });
      return html;
    }
    async function loadLogs(live) {
      const mine = cache.logSeq = (cache.logSeq || 0) + 1;  // eski qidiruv javobi yangisini bosib ketmasin
      const d = await api('api/admin/logs?level=' + cache.level + (cache.query ? '&q=' + encodeURIComponent(cache.query) : ''));
      if (!live() || mine !== cache.logSeq) return;
      cache.logs = d.items;
      const list = document.getElementById('log-list'), sub = document.getElementById('log-sub');
      if (!list) return;
      if (sub) sub.textContent = d.available ? 'So\'nggi 24 soatda ' + d.counts.warnings + ' ta ogohlantirish, ' + d.counts.errors + ' ta xato' : '';
      if (!d.available) { list.innerHTML = emptyState('terminal', 'Loglar ulanmagan', 'Serverda: docker compose logs --tail=200'); return; }
      list.innerHTML = d.items.length ? '<div class="group logs">' + logRows(d.items) + '</div>'
        : '<div class="group">' + emptyState('check', cache.query ? 'Topilmadi' : cache.level === 'all' ? 'Hali yozuv yo\'q' : 'Hammasi joyida',
          cache.query ? 'Boshqa so\'z bilan qidirib ko\'ring.' : cache.level === 'all' ? '' : 'Ogohlantirish va xatolar yo\'q.') + '</div>';
    }
    async function renderLogs(live) {
      $screen.innerHTML = back('Server') + '<div class="title">Loglar<small id="log-sub"></small></div>' +
        '<div class="seg">' + LEVELS.map((l) => '<button class="' + (cache.level === l[0] ? 'on' : '') + '" data-action="log-level" data-level="' + l[0] + '">' + l[1] + '</button>').join('') + '</div>' +
        '<div class="search-box" style="margin-top:10px">' + icon('search') + '<input type="search" placeholder="Qidirish…" data-search="logs" value="' + esc(cache.query) + '" maxlength="80"></div>' +
        '<div id="log-list">' + skeleton(6) + '</div>' +
        '<div class="btn-row"><button class="btn secondary" data-action="log-refresh">' + icon('refresh') + 'Yangilash</button>' +
        '<button class="btn ghost" data-action="log-send">' + icon('send') + 'Chatga fayl</button></div>' +
        '<p class="note">Kalit va tokenlar loglarda «…» bilan yopilgan. Bu yerda oxirgi yozuvlar; to\'liq fayl chatga yuboriladi.</p>';
      await loadLogs(live);
    }
    function logSheet(e) {
      openSheet('<h3 class="sheet-title">' + esc(e.name) + '<span class="badge ' + (e.level === 'error' ? 'bad' : e.level === 'warning' ? 'warn' : '') + '">' + esc(e.level) + '</span></h3>' +
        '<p class="sheet-sub">' + when(e.time, true) + ':' + esc(e.time.slice(17, 19)) + (e.old ? ' · oldingi ishga tushirishdan' : '') + '</p>' +
        '<div class="group"><div class="pre-text mono">' + esc(e.text) + '</div></div>');
    }

    // ---------------------------------------------------------- SOZLAMALAR (.env)
    function groupOf(id) { return ((cache.env || {}).groups || []).find((g) => g.id === id); }
    function fieldOf(name) {
      for (const g of (cache.env || {}).groups || []) {
        const f = g.fields.find((x) => x.name === name);
        if (f) return f;
      }
      return null;
    }
    async function loadEnv(force) {
      if (!cache.env || force) cache.env = await api('api/admin/env');
      cache.pending = cache.env.pending;
      return cache.env;
    }
    async function renderEnv(live) {
      const id = state.param && state.param.startsWith('env-') ? state.param.slice(4) : null;
      $screen.innerHTML = back(id ? 'Sozlamalar' : 'Admin') + '<div class="title">Sozlamalar</div>' + skeleton(6);
      const d = await loadEnv(true);
      if (!live()) return;
      if (id) return renderEnvGroup(groupOf(id));
      $screen.innerHTML = back('Admin') + '<div class="title">Sozlamalar<small>Serverdagi .env fayli. O\'zgarish bot qayta ishga tushgach kuchga kiradi</small></div>' +
        pendingCallout(d.pending) +
        (d.writable ? '' : '<div class="callout warn">' + icon('lock') + '<div>.env fayliga yozib bo\'lmaydi — sozlamalar faqat ko\'rish uchun.</div></div>') +
        '<div class="group" style="margin-top:12px">' + d.groups.map((g) => {
          const waiting = g.fields.filter((f) => f.pending).length;
          const badge = (g.connected === true ? '<span class="badge ok">ulangan</span>' : g.connected === false ? '<span class="badge">ulanmagan</span>' : '') +
            (waiting ? '<span class="badge warn">⟳ ' + waiting + '</span>' : '');
          return row(g.tile, g.icon, esc(g.title) + badge, esc(g.problems ? '⚠️ ' + g.problems[0] : g.hint), chev(), 'srv-go', 'data-to="admin/env-' + esc(g.id) + '"');
        }).join('') + '</div>' +
        '<p class="note">Qiymat saqlashdan oldin tekshiriladi: bot ishga tushmaydigan sozlama yozilmaydi. Kalit va tokenlar ko\'rsatilmaydi — faqat almashtiriladi. ' +
        'Har o\'zgarishdan oldingi .env nusxasi serverda saqlanadi. Chatda: /sozlama.</p>';
    }
    function renderEnvGroup(g) {
      if (!g) { $screen.innerHTML = back('Sozlamalar') + emptyState('alert', 'Topilmadi', 'Bunday sozlamalar guruhi yo\'q.'); return; }
      const d = cache.env;
      const rows = g.fields.map((f) => {
        const mark = f.pending ? '<span class="badge warn">⟳</span>' : '';
        const locked = f.scope !== 'app';
        if (f.kind === 'bool' && !locked && d.writable) {
          return '<label class="row no-tile env"><span class="body"><div class="label">' + esc(f.title) + mark + '</div>' + (f.hint ? '<div class="sub">' + esc(f.hint) + '</div>' : '') +
            '</span><span class="switch"><input type="checkbox" data-envtoggle="' + esc(f.name) + '"' + (f.value === 'on' ? ' checked' : '') + '><span></span></span></label>';
        }
        const many = f.kind === 'models';  // uchta model qiymat ustuniga sig'maydi — izoh qatorida ko'rsatiladi
        const sub = many ? f.shown.replace(/, /g, ' · ') : f.hint;
        const value = (many ? '' : '<span class="value' + (f.kind === 'secret' && !f.set ? ' dim' : '') + '">' + esc(f.shown) + '</span>') + (locked ? icon('lock', 'chev') : chev());
        return '<button class="row no-tile env" data-action="' + (locked ? 'env-locked' : d.writable ? 'env-edit' : 'none') + '" data-name="' + esc(f.name) + '"><span class="body"><div class="label">' + esc(f.title) + mark + '</div>' +
          (sub ? '<div class="sub">' + esc(sub) + '</div>' : '') + '</span>' + value + '</button>';
      }).join('');
      const extra = g.id === 'ai' ? row('ai-claude', 'key', 'AI kalitlari', 'zaxira Claude, OpenAI va Gemini kalitlari', chev(), 'srv-go', 'data-to="admin/ai"') : '';
      const canDrop = (g.id === 'meta' || g.id === 'instagram') && d.writable && g.fields.some((f) => f.set && f.scope === 'app' && !f.required);
      $screen.innerHTML = back('Sozlamalar') + '<div class="title">' + esc(g.title) +
        (g.connected === true ? '<span class="badge ok">ulangan</span>' : g.connected === false ? '<span class="badge">ulanmagan</span>' : '') + '<small>' + esc(g.hint) + '</small></div>' +
        pendingCallout(d.pending) +
        (g.problems ? '<div class="callout warn">' + icon('alert') + '<div>' + g.problems.map(esc).join('<br>') + '</div></div>' : '') +
        '<div class="group" style="margin-top:12px">' + extra + rows + '</div>' +
        (canDrop ? '<div class="btn-row"><button class="btn danger" data-action="env-drop" data-group="' + esc(g.id) + '">' + icon('x') + 'Ulanishni uzish</button></div>' : '') +
        '<p class="note">O\'zgarish bot qayta ishga tushgach kuchga kiradi. ' + icon('lock', 'inline') + ' belgili sozlamalar ilovadan o\'zgartirilmaydi.</p>';
    }

    function fieldInput(f) {
      if (f.kind === 'int' || f.kind === 'float') {
        return '<input name="value" type="number" inputmode="' + (f.kind === 'int' ? 'numeric' : 'decimal') + '" step="' + (f.kind === 'int' ? '1' : 'any') + '"' +
          (f.low != null ? ' min="' + f.low + '" max="' + f.high + '"' : '') + ' value="' + esc(f.value) + '" required>';
      }
      if (f.kind === 'time') return '<input name="value" type="time" value="' + esc(f.value === 'off' ? '' : f.value) + '" required>';
      if (f.kind === 'secret') return '<input name="value" type="password" autocomplete="off" autocapitalize="off" spellcheck="false" maxlength="500" required placeholder="Yangi qiymat">';
      return '<input name="value" type="text" autocomplete="off" autocapitalize="off" spellcheck="false" maxlength="300" value="' + esc(f.value) + '" placeholder="' + esc(f.example || '') + '">';
    }
    function fieldSheet(f) {
      const range = f.low != null ? f.low + '…' + f.high + (f.unit ? ' ' + f.unit : '') : '';
      const sub = [f.hint ? f.hint.charAt(0).toUpperCase() + f.hint.slice(1) : '', range ? 'Oraliq: ' + range : '',
        f.kind === 'secret' ? 'Hozir: ' + f.shown : (f.default_shown ? 'Standart: ' + f.default_shown : '')].filter(Boolean).map(esc).join('<br>');
      const head = '<h3 class="sheet-title">' + esc(f.title) + '</h3><p class="sheet-sub">' + sub + '</p>';
      if (f.kind === 'choice') {
        openSheet(head + '<div class="group">' + f.choices.map((c) => '<button class="option" data-action="env-pick" data-name="' + esc(f.name) + '" data-value="' + esc(c.value) + '">' +
          '<span class="body"><div>' + esc(c.label) + '</div>' + (c.value === f.default ? '<div class="sub">standart</div>' : '') + '</span>' +
          (c.value === f.value ? icon('check', 'mark') : '') + '</button>').join('') + '</div>');
        return;
      }
      let body;
      if (f.kind === 'models') {
        const now = f.value.split(',');
        body = ['Oddiy savol (arzon)', 'O\'rta savol', 'Murakkab savol (kuchli)'].map((label, i) => '<div class="field"><label>' + label + '</label><select name="m' + i + '">' +
          f.choices.map((c) => '<option value="' + esc(c.value) + '"' + (c.value === now[i] ? ' selected' : '') + '>' + esc(c.label) + '</option>').join('') + '</select></div>').join('');
      } else {
        body = '<div class="field"><label>' + (f.kind === 'secret' ? 'Yangi qiymat' : 'Qiymat' + (f.unit ? ' (' + esc(f.unit) + ')' : '')) + '</label>' + fieldInput(f) + '</div>' +
          (f.needs || []).map((n) => '<div class="field"><label>' + esc(n.title) + ' — manzil o\'zgarsa qayta kiritiladi</label>' +
            '<input name="need-' + esc(n.name) + '" type="password" autocomplete="off" autocapitalize="off" spellcheck="false" maxlength="500" placeholder="' + esc(n.hint) + '"></div>').join('');
      }
      const reset = f.kind === 'secret' ? (f.set && !f.required ? '<button class="btn danger" type="button" data-action="env-clear" data-name="' + esc(f.name) + '">O\'chirib tashlash</button>' : '')
        : f.kind === 'time' && f.off && f.value !== 'off' ? '<button class="btn ghost" type="button" data-action="env-pick" data-name="' + esc(f.name) + '" data-value="off">O\'chirish</button>'
          : (!f.is_default ? '<button class="btn ghost" type="button" data-action="env-clear" data-name="' + esc(f.name) + '">Standartga</button>' : '');
      openSheet(head + '<form data-form="env-field"><input type="hidden" name="name" value="' + esc(f.name) + '">' + body +
        '<div class="btn-row"><button class="btn" type="submit">Saqlash</button>' + reset + '</div></form>',
        (el) => { const first = el.querySelector('input:not([type=hidden]), select'); if (first && f.kind !== 'time') first.focus(); });
    }
    function lockedSheet(f) {
      const cmd = '/sozlama ' + f.name + ' ' + (f.kind === 'secret' ? 'QIYMAT' : (f.example || f.value || 'qiymat'));
      openSheet('<h3 class="sheet-title">' + esc(f.title) + '</h3><p class="sheet-sub">' + esc(f.kind === 'secret' ? f.shown : (f.value || '—')) + '</p>' +
        '<div class="callout">' + icon('lock') + '<div>' + esc(f.note || 'Ilovadan o\'zgartirilmaydi.') + '</div></div>' +
        (f.scope === 'chat' ? '<div class="group" style="margin-top:12px"><div class="pre-text mono">' + esc(cmd) + '</div></div>' +
          '<p class="note">Bot chatiga shu buyruqni yuboring. Kalit yoki token yozilgan xabarni bot darhol o\'chiradi.</p>' : '') +
        '<div class="btn-row"><button class="btn ghost" data-action="srv-close">Yopish</button></div>');
    }
    async function saveEnv(changes, done) {
      const r = await api('api/admin/env', { method: 'POST', body: { changes } });
      cache.env = r;
      cache.pending = r.pending;
      closeSheet(true);
      notify(r.warnings.length ? 'warning' : 'success');
      toast(r.warnings.length ? '⚠️ ' + r.warnings[0] : r.changed.length ? (done || 'Saqlandi — qayta ishga tushgach kuchga kiradi') : 'O\'zgarish yo\'q');
      const p = state.param || '';
      if (state.route !== 'admin' || !p.startsWith('env-')) { rerender(); return; }
      const y = window.scrollY;  // guruh sahifasi joyida yangilanadi — uzun ro'yxatda tepaga sakramaydi
      renderEnvGroup(groupOf(p.slice(4)));
      window.scrollTo(0, y);
    }

    // ---------------------------------------------------------- amallar
    const stage = (source, text) => guard(async () => {
      toast(text);
      const r = await api('api/admin/update/stage', { method: 'POST', body: { source } });
      notify('warning');
      updateSheet(r.staged);
    });
    const actions = {
      'srv-go': (el) => { closeSheet(true); location.hash = '#' + el.dataset.to; },
      'srv-close': () => closeSheet(),
      'srv-recheck': () => rerender(),
      'srv-update': () => guard(async () => {
        toast('GitHub tekshirilmoqda…');
        const c = await api('api/admin/update/check', { method: 'POST', body: {} });
        if (!c.newer) { checkSheet(c); return; }
        toast('v' + c.latest + ' yuklanmoqda…');
        const r = await api('api/admin/update/stage', { method: 'POST', body: { source: 'github' } });
        notify('warning');
        updateSheet(r.staged);
      }),
      'srv-stage': () => stage('github', 'GitHub\'dan yuklanmoqda…'),
      'srv-restore': () => stage('restore', 'Oldingi versiya tayyorlanmoqda…'),
      'srv-staged': () => { if (cache.server && cache.server.staged) updateSheet(cache.server.staged); },
      'srv-apply': () => guard(async () => {
        const s = cache.staged;
        if (!s) return;
        const r = await api('api/admin/update/apply', { method: 'POST', body: { id: s.id } });
        cache.staged = null;
        waitRestart(r.boot, 'v' + r.version + (r.restore ? ' tiklanmoqda…' : ' o\'rnatilmoqda…'), r.version);
      }),
      'srv-cancel': () => guard(async () => {
        const s = cache.staged;
        if (s) await api('api/admin/update/cancel', { method: 'POST', body: { id: s.id } });
        cache.staged = null;
        closeSheet(true);
        toast('Bekor qilindi — versiya o\'zgarmadi');
        rerender();
      }),
      'srv-restart': () => restartSheet((cache.server && cache.server.busy) || 0),
      'srv-restart-go': (el) => guard(async () => {
        try {
          const r = await api('api/admin/restart', { method: 'POST', body: { force: !!el.dataset.force } });
          waitRestart(r.boot);
        } catch (e) {
          if (e.code !== 'busy') throw e;
          notify('warning');
          restartSheet((e.data && e.data.busy) || 1);  // javob yozilmoqda — «baribir» tugmasi
        }
      }),
      'log-level': (el) => { cache.level = el.dataset.level; rerender(); },
      'log-refresh': () => rerender(),
      'log-open': (el) => { const e = (cache.logs || []).find((x) => String(x.id) === el.dataset.id); if (e) logSheet(e); },
      'log-send': () => guard(async () => { const r = await api('api/admin/logs/send', { method: 'POST', body: {} }); notify('success'); toast(r.message); }),
      'env-edit': (el) => { const f = fieldOf(el.dataset.name); if (f) fieldSheet(f); },
      'env-locked': (el) => { const f = fieldOf(el.dataset.name); if (f) lockedSheet(f); },
      'env-pick': (el) => guard(() => saveEnv({ [el.dataset.name]: el.dataset.value })),
      'env-clear': (el) => guard(() => saveEnv({ [el.dataset.name]: '' }, 'Standart qiymatga qaytarildi')),
      'env-drop': (el) => {
        const g = groupOf(el.dataset.group);
        if (!g) return;
        openSheet('<h3 class="sheet-title">' + esc(g.title) + ' — uzish</h3><p class="sheet-sub">Shu ulanishning kalit va manzillari .env dan o\'chiriladi. Qayta ulash uchun ularni yana kiritasiz.</p>' +
          '<div class="btn-row"><button class="btn danger" data-action="env-drop-go" data-group="' + esc(g.id) + '">Uzish</button><button class="btn ghost" data-action="srv-close">Bekor</button></div>');
      },
      'env-drop-go': (el) => guard(async () => {
        const g = groupOf(el.dataset.group);
        if (!g) return;
        const changes = {};
        g.fields.filter((f) => f.scope === 'app' && !f.required && f.set).forEach((f) => { changes[f.name] = ''; });
        await saveEnv(changes, 'Ulanish uzildi — qayta ishga tushgach kuchga kiradi');
      }),
    };
    const forms = {
      'env-field': (fd) => guard(async () => {
        const f = fieldOf(String(fd.get('name')));
        if (!f) return;
        const changes = {};
        changes[f.name] = f.kind === 'models' ? [0, 1, 2].map((i) => fd.get('m' + i)).join(',') : String(fd.get('value') || '').trim();
        (f.needs || []).forEach((n) => { const v = String(fd.get('need-' + n.name) || '').trim(); if (v) changes[n.name] = v; });
        await saveEnv(changes);
      }),
    };
    function change(t) {
      const name = t.dataset.envtoggle;
      if (!name) return;
      guard(() => saveEnv({ [name]: t.checked ? 'on' : 'off' })).then((ok) => { if (!ok) t.checked = !t.checked; });
    }
    let timer = null;
    function input(t) {  // loglar qidiruvi: yozib bo'lgach bir marta so'raladi
      if (t.dataset.search !== 'logs') return;
      clearTimeout(timer);
      const mine = seq();
      timer = setTimeout(() => {
        cache.query = t.value.trim();
        loadLogs(() => seq() === mine).catch((e) => toast(e.message));
      }, 300);
    }

    return { actions, forms, change, input, render: { server: renderServer, logs: renderLogs, env: renderEnv } };
  };
})();
