/* TTA Yordamchi Mini App — «Hisobotlar» bo'limi, v1.24: Lidlar (ro'yxat, karta, natijani belgilash), qayta qo'ng'iroq
   navbati, «Yana» (Operatorlar, Vaucherlar, Reklama, tezkor amallar). API: bot/reports/leadapi.py.
   report.js uni window.TTALeads(App, umumiy yordamchilar) bilan ulaydi va ekran / amal / formalarini o'zinikiga qo'shadi. */
(function () {
  'use strict';
  const VPERIODS = [['today', 'Bugun'], ['this_week', 'Hafta'], ['this_month', 'Oy'], ['last_month', 'O\'tgan oy']];
  const VTILES = ['Bugun', 'Shu hafta', 'Shu oy'];
  const QSTATES = [['overdue', '⏰ Vaqti o\'tgan'], ['today', '📅 Bugun'], ['later', 'Keyingi kunlar']];
  const SEG_DAYS = [7, 30];
  const DAY_RE = /^\d{4}-\d{2}-\d{2}$/;

  window.TTALeads = function (A, R) {
    const { api, esc, row, chev, emptyState, skeleton, openSheet, closeSheet, toast, notify, guard, state, rerender } = A;
    const { avatar, hbar, noGroups, owner, sameScreen } = R;
    const icon = window.icon;
    const tg = window.Telegram && window.Telegram.WebApp;
    const $screen = document.getElementById('screen');
    const cache = { status: '', query: '', vperiod: 'this_month', vstatus: '', vquery: '', segDays: SEG_DAYS[0], loads: 0 };
    const seq = () => (A.seq ? A.seq() : 0);
    const up = '<button class="back" data-action="rm-up">' + icon('chevronLeft') + 'Yana</button>';
    const dm = (x) => x.slice(8, 10) + '.' + x.slice(5, 7);
    const period = (d) => dm(d.start) + ' ' + d.start.slice(11) + ' → ' + dm(d.end) + ' ' + d.end.slice(11);
    const fact = (k, v) => '<div class="hist"><span>' + k + '</span><span>' + v + '</span></div>';
    const tile = (k, v, s, cls) => '<div class="stat-tile' + (cls ? ' ' + cls : '') + '"><div class="k">' + esc(k) + '</div><div class="v">' + esc(v) +
      '</div>' + (s ? '<div class="s">' + esc(s) + '</div>' : '') + '</div>';
    const fchip = (action, key, on, label, n) => '<button class="fchip' + (on ? ' on' : '') + '" data-action="' + action + '" data-key="' + esc(key) + '">' +
      label + (n == null ? '' : ' <b>' + n + '</b>') + '</button>';
    const cap = (text) => (text ? text.charAt(0).toUpperCase() + text.slice(1) : '');
    const plain = (text) => String(text || '').replace(/^(?:\uD83D\uDD14|\uD83D\uDD15)\s*/, '');  // 🔔 / 🔕 — belgi yonida takrorlanmasin
    function pick(el) {  // tanlov darhol ko'rinsin — ma'lumot kelishini kutmasdan
      el.parentNode.querySelectorAll('button').forEach((b) => {
        const on = b === el;
        b.classList.toggle('on', on);
        if (b.hasAttribute('aria-selected')) b.setAttribute('aria-selected', on);
      });
    }
    function openLink(url) {
      if (!url) return;
      try {
        if (tg && tg.openTelegramLink && /^https:\/\/t\.me\//.test(url)) return tg.openTelegramLink(url);
      } catch (e) { /* eski mijoz */ }
      window.open(url, '_blank');
    }

    // Eslatmalar kimga yetadi (v1.24.1): operatorlar botni ochmagan bo'lsa — ogohlantirish va bot havolasini ulashish
    function reachCallout(reach, isOwner, brief) {  // brief — ro'yxat tepasida qisqa ko'rinish
      if (!reach || !reach.operators || reach.ready >= reach.operators) return '';
      cache.reach = reach;
      const text = brief ? 'Eslatmalar operatorlarga yetmayapti: ' + reach.operators + ' tadan hech biri botda «Start» bosmagan.'
        : reach.ready ? reach.operators + ' ta operatordan ' + reach.ready + ' tasi eslatma oladi. Qolganlari botda «Start» bosishi kerak — kimligi «Operatorlar»da ko\'rinadi.'
          : 'Eslatmalar hech kimga yetmayapti: ' + reach.operators + ' ta operatordan hech biri botni ochmagan. Botda «Start» bosishsa, belgilanmagan lidlar va qayta qo\'ng\'iroq eslatmalari lichkasiga boradi.';
      return '<div class="callout warn" id="reach-note">' + icon('alert') + '<div>' + text +
        (isOwner && reach.bot ? '<div class="callout-actions"><button class="btn small secondary" data-action="rl-share">' + icon('send') + 'Bot havolasini yuborish</button></div>' : '') +
        '</div></div>';
    }
    function shareBot() {
      const reach = cache.reach;
      if (!reach || !reach.bot) return;
      const text = 'Lidlar bo\'yicha eslatmalar kelishi uchun shu botni ochib «Start» tugmasini bosing';
      openLink('https://t.me/share/url?url=' + encodeURIComponent('https://t.me/' + reach.bot) + '&text=' + encodeURIComponent(text));
    }

    // ---------------------------------------------------------- LIDLAR
    function segTabs(active, count) {
      const tab = (id, label) => '<button role="tab" aria-selected="' + (active === id) + '" class="' + (active === id ? 'on' : '') +
        '" data-action="rl-tab" data-tab="' + id + '"' + (id === 'queue' ? ' id="lead-queue-tab"' : '') + '>' + label + '</button>';
      return '<div class="seg" role="tablist">' + tab('day', 'Kun bo\'yicha') + tab('queue', 'Qayta qo\'ng\'iroq' + (count ? ' · ' + count : '')) + '</div>';
    }
    function leadRow(x, backlog) {  // backlog — hammasi belgilanmagan: natija o'rnida telefon
      const facts = [x.course, x.district].filter(Boolean).join(' · ') || (backlog ? '' : x.phones[0]) || '';
      let result;
      if (backlog) {
        result = x.phones.length ? '<div class="sub who">' + esc(x.phones.join(', ')) + '</div>' : '';
      } else if (x.status) {
        const what = x.comment ? '«' + x.comment + '»' : x.label;
        result = '<div class="sub who">' + esc(x.by.length ? x.by.join(', ') + (what ? ' · ' + what : '') : what) + '</div>';
      } else {
        result = '<div class="sub who warn">hali hech kim belgilamagan</div>';
      }
      return '<button class="row lead" data-action="rl-open" data-id="' + x.id + '">' +
        (x.status ? '<span class="tile emoji">' + esc(x.status) + '</span>' : '<span class="tile none">' + icon('clock') + '</span>') +
        '<span class="body"><div class="label">' + esc(x.name) + (x.voucher ? '<span class="badge ok">vaucher</span>' : '') +
        (x.callback ? '<span class="badge warn">qayta</span>' : '') + '</div>' + (facts ? '<div class="sub">' + esc(facts) + '</div>' : '') + result + '</span>' +
        '<span class="when">' + esc(x.when) + '</span></button>';
    }
    function leadsBody(d) {
      const c = d.counts;
      let html = '';
      const backlog = d.mode === 'backlog';
      if (d.mode === 'day') {
        html += '<div class="period-nav" style="margin:0 0 10px"><button class="pill" data-action="rl-day" data-day="' + esc(d.prev) + '" aria-label="Oldingi kun">' + icon('chevronLeft') + '</button>' +
          '<span class="when">' + esc(period(d)) + (d.live ? ' <span class="live">jonli</span>' : '') + '</span>' +
          '<button class="pill" ' + (d.next ? 'data-action="rl-day" data-day="' + esc(d.next) + '"' : 'disabled') + ' aria-label="Keyingi kun">' + icon('chevronRight') + '</button></div>';
      }
      if (d.role === 'owner' && d.mode !== 'search' && d.reach && !d.reach.ready) html += '<div style="margin-bottom:10px">' + reachCallout(d.reach, true, true) + '</div>';
      if (backlog) {  // so'nggi kunlarda tushgan, hali hech kim belgilamagan lidlar — bir ro'yxatda
        html += '<div class="filters"><button class="fchip" data-action="rl-backlog" data-on="0">' + icon('chevronLeft') + 'Kun bo\'yicha</button>' +
          '<span class="fchip on">Belgilanmagan · ' + d.backlog.days + ' kun <b>' + c.all + '</b></span></div>';
      } else {
        html += '<div class="filters">' + fchip('rl-filter', '', !cache.status, 'Hammasi', c.all) +
          fchip('rl-filter', 'unmarked', cache.status === 'unmarked', 'Belgilanmagan', c.unmarked) +
          d.statuses.filter((s) => c[s.emoji] || cache.status === s.emoji).map((s) => fchip('rl-filter', s.emoji, cache.status === s.emoji, esc(s.emoji + ' ' + s.label), c[s.emoji] || 0)).join('') +
          (c[d.other] ? fchip('rl-filter', d.other, cache.status === d.other, esc(d.other) + ' aniqlanmagan', c[d.other]) : '') + '</div>';
      }
      const beyond = d.mode === 'day' && d.backlog && d.backlog.count > c.unmarked;  // boshqa kunlarda ham belgilanmaganlar bor
      const all = beyond ? '<div class="group" style="margin-bottom:10px"><button class="row no-tile" data-action="rl-backlog" data-on="1"><span class="body"><div class="label">Belgilanmagan — so\'nggi ' + d.backlog.days + ' kun</div>' +
        '<div class="sub">hali hech kim qo\'ng\'iroq qilmagan lidlar</div></span><span class="value">' + d.backlog.count + ' ta</span>' + chev() + '</button></div>' : '';
      html += all;
      if (d.items.length) {
        html += '<div class="group">' + d.items.map((x) => leadRow(x, backlog)).join('') + '</div>';
      } else {
        html += '<div class="group">' + (d.mode === 'search' ? emptyState('search', 'Topilmadi', 'So\'nggi ' + d.search_days + ' kunda bunday lid yo\'q. Ism yoki telefon raqamining bir qismini yozing.')
          : backlog ? emptyState('check', 'Hammasi belgilangan', 'So\'nggi ' + d.backlog.days + ' kunda tushgan lidlarning hammasiga kimdir javob bergan.')
            : cache.status ? emptyState('check', 'Bu natijada lid yo\'q', 'Boshqa filtrni tanlang.')
              : emptyState('inbox', 'Bu davrda lid yo\'q', 'Lid guruhga tushishi yoki belgilanishi bilan shu yerda ko\'rinadi.')) + '</div>';
      }
      if (d.total > d.shown) html += '<p class="note">Ko\'p — eng so\'nggi ' + d.shown + ' tasi ko\'rsatildi (jami ' + d.total + '). Qidiruvdan foydalaning.</p>';
      if (d.note) html += '<p class="note">' + esc(d.note) + '</p>';
      if (d.role === 'owner' && ((d.mode === 'day' && d.live && c.unmarked) || (backlog && c.all))) {
        html += '<div class="btn-row"><button class="btn secondary" data-action="rl-remind">' + icon('bell') + 'Operatorlarga eslatish</button></div>';
      }
      html += '<p class="note">' + (d.mode === 'search' ? 'Qidiruv so\'nggi ' + d.search_days + ' kundagi lidlar ichidan' + (d.role === 'owner' ? ' — ism yoki telefon bo\'yicha.' : ' — ism bo\'yicha.')
        : backlog ? 'So\'nggi ' + d.backlog.days + ' kunda tushgan va hali hech kim belgilamagan lidlar, yangilari tepada. Lidni bosing — ' + (d.role === 'owner' ? 'qo\'ng\'iroq va natijani belgilash.' : 'ariza matni.')
          : 'Shu davrda tushgan yoki belgilangan lidlar; natija — hozirgi holat. Lidni bosing — tarix' + (d.role === 'owner' ? ', qo\'ng\'iroq va natijani belgilash.' : '.')) + '</p>';
      return html;
    }
    function leadDay() { return DAY_RE.test(state.param || '') ? state.param : ''; }
    async function loadLeads(live) {
      const mine = ++cache.loads;
      const q = [];
      const day = leadDay();
      if (day) q.push('day=' + encodeURIComponent(day));
      if (cache.backlog) q.push('scope=backlog');
      else if (cache.status) q.push('status=' + encodeURIComponent(cache.status));
      if (cache.query) q.push('q=' + encodeURIComponent(cache.query));
      const d = await api('api/report/leads' + (q.length ? '?' + q.join('&') : ''));
      if (!live() || mine !== cache.loads) return;
      cache.leads = d;
      const body = document.getElementById('lead-body'), sub = document.getElementById('lead-sub'), tab = document.getElementById('lead-queue-tab');
      if (!body) return;
      if (!d.has_groups) { body.innerHTML = noGroups(d.role === 'owner'); return; }
      const c = d.counts;
      if (sub) {
        sub.textContent = d.mode === 'search' ? 'Qidiruv · ' + c.all + ' ta topildi'
          : d.mode === 'backlog' ? 'So\'nggi ' + d.backlog.days + ' kun · ' + c.all + ' ta lid belgilanmagan'
            : d.label + ' · ' + c.all + ' ta lid' + (c.unmarked ? ' · ' + c.unmarked + ' tasi belgilanmagan' : '');
      }
      if (tab) tab.textContent = 'Qayta qo\'ng\'iroq' + (d.callbacks.total ? ' · ' + d.callbacks.total : '');
      body.innerHTML = leadsBody(d);
    }
    async function renderLeads(live) {
      if (state.param === 'queue') return renderQueue(live);
      $screen.innerHTML = '<div class="title">Lidlar<small id="lead-sub">&nbsp;</small></div>' + segTabs('day', 0) +
        '<div class="search-box" style="margin-top:10px">' + icon('search') + '<input type="search" placeholder="' + (owner() ? 'Ism yoki telefon…' : 'Ism bo\'yicha qidirish…') +
        '" data-search="r-leads" value="' + esc(cache.query) + '" maxlength="60" autocomplete="off"></div>' +
        '<div id="lead-body">' + skeleton(6) + '</div>';
      await loadLeads(live);
    }
    const reloadLeads = () => { const mine = seq(); return loadLeads(() => seq() === mine); };

    // ---------------------------------------------------------- lid kartasi
    function historyRow(h) {
      let what;
      if (h.kind === 'reaction') {
        what = h.removed ? 'belgini olib tashladi' : h.status ? esc(h.status + ' ' + h.label) : 'reaksiya ' + esc(h.emoji || '') + ' <i>(status emas)</i>';
      } else {
        what = (h.status ? esc(h.status + ' ' + h.label) + ' · ' : '') + 'izoh' + (h.pending ? ' <i>(tahlil kutilmoqda)</i>' : h.aside ? ' <i>(natija emas)</i>' : '');
      }
      const extra = [h.reason ? 'sabab: ' + h.reason : '', h.callback ? '🔁 ' + h.callback : ''].filter(Boolean).join(' · ');
      return '<div class="hist ev' + (h.ignored ? ' dim' : '') + '"><span><b>' + esc(h.who) + '</b> — ' + what + (h.ignored ? ' · sanalmaydi' : '') +
        (h.text ? '<div class="quote">' + esc(h.text) + '</div>' : '') + (extra ? '<div class="quote plain">' + esc(extra) + '</div>' : '') + '</span><span>' + esc(h.at) + '</span></div>';
    }
    function leadHtml(d) {
      const isOwner = d.role === 'owner';
      const result = d.status ? esc(d.status + ' ' + (d.label || '')) + (d.by.length ? ' — ' + esc(d.by.join(', ')) : '') : 'hali belgilanmagan';
      let html = '<h3 class="sheet-title">' + esc(d.name) + '</h3><p class="sheet-sub">' + esc(d.when) + ' · ' + result + '</p>';
      const phones = d.phones.map((p, i) => isOwner && d.tel && d.tel[i] ? '<a href="tel:' + esc(d.tel[i]) + '">' + esc(p) + '</a>' : esc(p));
      const facts = [];
      if (phones.length) facts.push(fact('Telefon', phones.join('<br>')));
      if (d.course) facts.push(fact('Kurs', esc(d.course)));
      if (d.district) facts.push(fact('Tuman', esc(d.district)));
      if (d.age) facts.push(fact('Yoshi', esc(d.age)));
      if (d.voucher) facts.push(fact('Vaucher', esc(d.voucher)));
      if (facts.length) html += '<div class="group">' + facts.join('') + '</div>';
      else if (d.stub) html += '<p class="note">Bu post bot kuzatishni boshlashidan oldin yozilgan — mazmuni noma\'lum, faqat belgilari sanaladi.</p>';
      if (d.link) html += '<div class="btn-row"><button class="btn secondary" data-action="rl-link">' + icon('external') + 'Postni guruhda ochish</button></div>';
      if (d.followups.length) {
        html += '<div class="section"><div class="section-h">Qayta qo\'ng\'iroq</div><div class="group">' + d.followups.map((f) =>
          '<div class="hist ev"><span><b>' + esc(f.who) + '</b> — ' + esc(f.note) + (f.overdue ? '<span class="badge bad">vaqti o\'tgan</span>' : '') + '</span><span>' + esc(f.due) +
          (isOwner ? ' <button class="x" data-action="rl-drop" data-id="' + f.id + '" aria-label="Navbatdan olib tashlash">' + icon('x') + '</button>' : '') + '</span></div>').join('') + '</div></div>';
      }
      html += '<div class="section"><div class="section-h">Tarix</div><div class="group">' + (d.history.length ? d.history.map(historyRow).join('')
        : '<div class="hist"><span>Hali hech kim belgilamagan</span><span></span></div>') + '</div></div>';
      if (isOwner) {
        html += '<div class="section"><div class="section-h">Natijani belgilash</div><div class="group">' +
          d.statuses.map((s) => '<button class="option" data-action="rl-mark" data-status="' + esc(s.emoji) + '"><span class="tile emoji">' + esc(s.emoji) + '</span>' +
            '<span class="body"><div>' + esc(s.label) + '</div></span>' + (d.mine === s.emoji ? icon('check', 'mark') : '') + '</button>').join('') +
          (d.mine ? '<button class="option" data-action="rl-mark" data-status=""><span class="tile none">' + icon('x') + '</span><span class="body"><div>Belgimni olib tashlash</div></span></button>' : '') +
          '</div><p class="note">O\'zingiz qo\'ng\'iroq qilgan bo\'lsangiz belgilang: guruhda reaksiya qo\'ygandek sanaladi (hisobotda sizning qo\'ng\'irog\'ingiz), bot belgini postga ham qo\'yadi.</p></div>';
      }
      if (d.text) html += '<div class="section"><div class="section-h">Ariza matni</div><div class="group"><div class="pre-text">' + esc(d.text) + '</div></div></div>';
      return html;
    }
    async function leadSheet(id) {
      const mine = seq();
      const d = await api('api/report/leads/' + id);
      if (!sameScreen(mine)) return;
      cache.lead = d;
      openSheet(leadHtml(d));
    }
    function refreshAfterLead() {  // karta yopilgach ro'yxat yangilanadi (o'rni saqlanadi); navbat ekrani — qaytadan
      closeSheet();
      if (state.route === 'r-leads' && state.param !== 'queue') reloadLeads().catch((e) => toast(e.message)); else rerender();
    }

    // ---------------------------------------------------------- QAYTA QO'NG'IROQ NAVBATI
    function queueRow(x, someReach) {
      const why = (x.kind === 'callback' ? '«' + x.note + '»' : x.note) + ' · ' + x.since;
      return '<button class="row lead" data-action="rl-open" data-id="' + x.lead_id + '">' + avatar(x.who) +
        '<span class="body"><div class="label">' + esc(x.name) + '</div><div class="sub">' + esc([x.who, x.course].filter(Boolean).join(' · ')) + '</div>' +
        '<div class="sub who">' + esc(why) + (someReach && x.reminded && !x.notified ? ' · ⚠️ eslatma yetmadi' : '') + '</div></span>' +
        '<span class="when' + (x.state === 'overdue' ? ' bad' : '') + '">' + esc(x.due) + '</span></button>';
    }
    async function renderQueue(live) {
      const head = (n) => '<div class="title">Lidlar<small>Qayta qo\'ng\'iroq navbati' + (n == null ? '' : ' · ' + n + ' ta') + '</small></div>' + segTabs('queue', n || 0);
      $screen.innerHTML = head(null) + skeleton(5);
      const stale = cache.qview === 'stale';
      const d = await api('api/report/callbacks' + (stale ? '?view=stale' : ''));
      if (!live()) return;
      cache.queue = d;
      const c = d.counts, w = d.week;
      const someReach = !d.reach || d.reach.ready > 0;
      const row = (x) => queueRow(x, someReach);
      let html = head(d.active);
      const note = reachCallout(d.reach, d.role === 'owner');
      if (note) html += '<div style="margin-top:10px">' + note + '</div>';
      if (d.stale || stale) {  // eskirganlar bo'lsa — ikki ko'rinish
        html += '<div class="filters" style="margin-top:10px">' + fchip('rl-qview', 'active', !stale, 'Faol', d.active) +
          fchip('rl-qview', 'stale', stale, 'Eskirgan', d.stale) + '</div>';
      }
      if (stale) {
        html += d.items.length ? '<div class="group">' + d.items.map(row).join('') + '</div>'
          : '<div class="group">' + emptyState('check', 'Eskirgan va\'da yo\'q', '') + '</div>';
        if (d.total > d.items.length) html += '<p class="note">Ko\'p — eng so\'nggi ' + d.items.length + ' tasi ko\'rsatildi (jami ' + d.total + ').</p>';
        html += '<p class="note">Vaqti o\'tganiga ' + d.stale_days + ' kundan oshgan va\'dalar: navbatda ko\'rsatilmaydi va sanalmaydi, bazada turadi. Lid hali kerak bo\'lsa — oching va natijasini belgilang.</p>';
        $screen.innerHTML = html;
        return;
      }
      html += '<div class="stats" style="margin-top:12px">' + tile('Vaqti o\'tgan', c.overdue, '', c.overdue ? 'alarm' : '') +
        tile('Bugun', c.today) + tile('Keyin', c.later) + '</div>';
      QSTATES.forEach(([key, label]) => {
        const items = d.items.filter((x) => x.state === key);
        if (items.length) html += '<div class="section"><div class="section-h">' + label + ' · ' + c[key] + '</div><div class="group">' + items.map(row).join('') + '</div></div>';
      });
      if (!d.total) html += '<div class="group" style="margin-top:12px">' + emptyState('check', 'Navbat bo\'sh', 'Qayta qo\'ng\'iroq va\'dalari shu yerda ko\'rinadi.') + '</div>';
      if (d.total > d.items.length) html += '<p class="note">Ko\'p — vaqti yaqin ' + d.items.length + ' tasi ko\'rsatildi (jami ' + d.total + ').</p>';
      if (w.due && d.by_person.length) {
        const max = Math.max(...d.by_person.map((p) => p.due));
        html += '<div class="section"><div class="section-h">So\'nggi 7 kun · bajarildi / jami</div><div class="group">' +
          d.by_person.map((p) => hbar(esc(p.name), p.due, max, p.done + ' / ' + p.due)).join('') + '</div></div>';
      }
      html += '<p class="note">' + (w.due ? 'So\'nggi 7 kunda vaqti kelgan ' + w.due + ' tadan ' + w.done + ' tasi bajarildi' + (w.missed ? ', ' + w.missed + ' tasi qolib ketdi' : '') + '. ' : '') +
        'Operator «ertaga qilaman» deb yozsa yoki 🆒 / 🤔 qo\'ysa, vaqti kelganda bot unga lichkada eslatadi' +
        (d.enabled ? '' : ' (hozir eslatma o\'chiq — Yana → Sozlamalar)') + '. Lidga yangi belgi qo\'yilsa — navbatdan chiqadi' +
        (d.stale ? '; ' + d.stale_days + ' kundan ortiq kutgani — «Eskirgan»ga o\'tadi' : '') + '.</p>';
      $screen.innerHTML = html;
    }

    // ---------------------------------------------------------- YANA
    const go = (t, ic, label, sub, to) => row(t, ic, label, sub, chev(), 'rm-go', 'data-to="' + to + '"');
    async function renderMore(live) {
      $screen.innerHTML = '<div class="title">Yana</div>' + skeleton(5);
      const d = await api('api/report/more');
      if (!live()) return;
      cache.more = d;
      cache.viaHub = false;
      const isOwner = d.role === 'owner';
      const cb = d.callbacks, v = d.vouchers;
      let html = '<div class="title">Yana<small>' + (isOwner ? 'Operatorlar, vaucherlar, reklama va tezkor amallar' : 'Operatorlar, vaucherlar va navbat') + '</small></div>';
      html += '<div class="group">' +
        go('group', 'users', 'Operatorlar', !d.operators ? 'ro\'yxat kiritilmagan'
          : d.reach && d.reach.ready < d.reach.operators ? d.reach.operators + ' ta operator · ' + (d.reach.ready ? d.reach.ready + ' tasi eslatma oladi' : '⚠️ eslatma hech kimga yetmayapti')
            : d.operators + ' ta operator · natijalari' + (isOwner ? ' va ro\'yxat' : ''), 'r-ops') +
        go('voucher', 'fileText', 'Vaucherlar', v.connected || v.total ? 'ro\'yxatda ' + v.total + ' ta odam' : 'vaucher guruhi ulanmagan', 'r-vouchers') +
        (isOwner ? go('ads', 'megaphone', 'Reklama', d.ads.connected ? 'Meta Ads: sarf, lid narxi, kimga arzon' : 'lid oqimi nazorati · Meta Ads ulanmagan', 'r-ads') : '') +
        go('history', 'phone', 'Qayta qo\'ng\'iroq', cb.total ? 'navbatda ' + cb.total + ' ta' + (cb.overdue ? ' · ' + cb.overdue + ' tasi vaqti o\'tgan' : '') : 'navbat bo\'sh', 'r-leads/queue') +
        '</div>';
      if (isOwner) {
        html += '<div class="section"><div class="section-h">Hozir olish · chatga keladi</div><div class="group">' +
          row('journal', 'fileText', 'Kundalik', 'hozirgi holat: raqamlar, navbat, vazifalar', chev(), 'rm-journal') +
          row('advice', 'sparkles', 'AI tavsiya', d.advice.busy ? 'tahlil ketmoqda — chatga keladi' : esc(d.advice.model) + ' · 1–3 daqiqa', chev(), 'rm-advice') +
          row('xlsx', 'table', 'Excel — ixtiyoriy davr', 'sanalarni tanlang · to\'liq nusxa', chev(), 'rm-excel') +
          '</div><p class="note">Kundalik ' + (d.journal.enabled ? 'har ish kuni ' + esc(d.journal.time) + ' da' : 'avtomatik kelmaydi') + ', tavsiya ' +
          (d.advice.enabled ? esc(d.advice.time) + ' da o\'zi keladi' : 'avtomatik kelmaydi') + ' — bu yerda istalgan payt olasiz. Haftalik va oylik Excel — Arxiv.</p></div>';
        html += '<div class="group" style="margin-top:14px">' + go('settings', 'sliders', 'Sozlamalar', 'guruhlar, statuslar, jadval, kirish', 'r-set') + '</div>';
      }
      $screen.innerHTML = html;
    }
    function adviceSheet() {
      const a = (cache.more || {}).advice || {};
      openSheet('<h3 class="sheet-title">AI tavsiya</h3><p class="sheet-sub">' + esc(a.model || 'AI') + ' kun natijalari, lidlar, izohlar, vaucher va vazifalarni ko\'rib, nimani yaxshilashni yozadi. Javob chatga keladi.</p>' +
        '<div class="group">' +
        '<button class="option" data-action="rm-advice-go" data-when="today"><span class="tile advice">' + icon('sparkles') + '</span><span class="body"><div>Hozirgi holat bo\'yicha</div>' +
        '<div class="sub">bugungi kun tugamasdan · yangi tahlil</div></span></button>' +
        '<button class="option" data-action="rm-advice-go" data-when="last"><span class="tile history">' + icon('calendar') + '</span><span class="body"><div>So\'nggi tugagan kun bo\'yicha</div>' +
        '<div class="sub">tayyori bo\'lsa — o\'sha keladi (bepul)</div></span></button></div>' +
        '<p class="note">Yangi tahlil pullik (kuchli model) — xarajati «Xarajat»da «💡 Kunlik tavsiya» qatorida. Tavsiyaga chatda javob yozsangiz, AI shu bo\'yicha davom ettiradi.</p>');
    }
    function excelSheet() {
      const m = cache.more || {};
      const today = m.today || new Date().toISOString().slice(0, 10);
      const since = m.since && m.since <= today ? m.since : '';
      let from = today.slice(0, 8) + '01';
      if (since && from < since) from = since;
      openSheet('<h3 class="sheet-title">Excel — ixtiyoriy davr</h3><p class="sheet-sub">Tanlangan kunlar bo\'yicha hisobot fayli chatingizga keladi</p>' +
        '<form data-form="rm-excel"><div class="field-row"><div class="field"><label>Boshlanishi</label><input type="date" name="from" required value="' + esc(from) + '"' +
        (since ? ' min="' + esc(since) + '"' : '') + ' max="' + esc(today) + '"></div>' +
        '<div class="field"><label>Tugashi</label><input type="date" name="to" required value="' + esc(today) + '"' + (since ? ' min="' + esc(since) + '"' : '') + ' max="' + esc(today) + '"></div></div>' +
        '<button class="btn" type="submit">' + icon('send') + 'Chatga yuborish</button></form>' +
        '<p class="note">100 kungacha. 🔓 To\'liq nusxa (telefon raqamlari bilan) faqat sizga keladi. Varaqlar: Umumiy, Kunlar, Lidlar, Vazifalar.</p>');
    }

    // ---------------------------------------------------------- VAUCHERLAR
    function voucherRow(p, i) {
      return '<button class="row lead" data-action="rv-open" data-i="' + i + '">' + avatar(p.name) +
        '<span class="body"><div class="label">' + esc(p.name) + '</div><div class="sub">' + esc([p.course, p.sent_by].filter(Boolean).join(' · ')) + '</div>' +
        '<div class="sub who">' + esc(p.status) + (p.status_at ? ' · ' + esc(p.status_at.slice(0, 5)) : '') + (p.lead ? ' · lidlardan' : '') + '</div></span>' +
        '<span class="when">' + esc((p.sent_at || '').slice(0, 5)) + '</span></button>';
    }
    function vouchersTop(d) {  // d yo'q — yuklanmoqda: kataklar joyi band turadi, ekran sakramaydi
      const s = d ? d.summary : null;
      const now = d ? d.period : cache.vperiod;
      const changes = (p) => p.changes.map((c) => c.label.split(' ')[0] + c.count).concat(p.weak ? ['⚠️' + p.weak] : []).join(' ');
      let html = '<div class="stats">' + (s ? s.periods.map((p) => tile(p.label, p.sent, changes(p))).join('') : VTILES.map((k) => tile(k, '–')).join('')) + '</div>';
      if (s && !s.connected) {
        html += '<div class="callout warn" style="margin-top:12px">' + icon('alert') + '<div>Vaucher guruhi ulanmagan. Botni guruhga qo\'shing (admin qiling) va «📄 Vaucherlar» deb belgilang' +
          (d.role === 'owner' ? ' — Yana → Sozlamalar → Guruhlar.' : '.') + '</div></div>';
      }
      return html + '<div class="seg dense" role="tablist" style="margin-top:12px">' + VPERIODS.map((x) => '<button role="tab" aria-selected="' + (x[0] === now) + '" class="' + (x[0] === now ? 'on' : '') +
        '" data-action="rv-period" data-key="' + x[0] + '">' + x[1] + '</button>').join('') + '</div>';
    }
    function vouchersBody(d) {
      const s = d.summary;
      let html = '<div class="filters">' + fchip('rv-status', '', !d.status, 'Hammasi', null) +
        d.statuses.filter((x) => x.key !== 'other' || d.status === 'other').map((x) => fchip('rv-status', x.key, d.status === x.key, esc(x.label), null)).join('') + '</div>';
      html += '<div class="section" style="margin-top:6px"><div class="section-h">' + (d.query ? 'Topildi' : 'Davrda yuborilgan yoki holati o\'zgargan') + ' · ' + d.total + ' ta</div><div class="group">' +
        (d.people.length ? d.people.map(voucherRow).join('') : emptyState('fileText', d.query || d.status ? 'Topilmadi' : 'Bu davrda yozuv yo\'q',
          d.query || d.status ? 'Boshqa davr yoki filtrni tanlang.' : 'Xodimlar vaucher guruhiga yozgan odamlar AI tomonidan shu ro\'yxatga qo\'shiladi.')) + '</div></div>';
      if (d.total > d.shown) html += '<p class="note">Ko\'p — eng so\'nggi ' + d.shown + ' tasi ko\'rsatildi. Qidiruvdan foydalaning.</p>';
      if (d.by_sender.length) {
        const max = Math.max(...d.by_sender.map((x) => x.sent));
        html += '<div class="section"><div class="section-h">Kim yubordi</div><div class="group">' + d.by_sender.map((x) => hbar(esc(x.name), x.sent, max)).join('') + '</div></div>';
      }
      if (d.by_course.length) {
        const max = Math.max(...d.by_course.map((x) => x.sent));
        html += '<div class="section"><div class="section-h">Kurslar</div><div class="group">' + d.by_course.map((x) => hbar(esc(cap(x.course)), x.sent, max)).join('') + '</div></div>';
      }
      const fl = d.from_leads;
      if (fl && fl.of_sent) {
        html += '<div class="section"><div class="section-h">Lidlardan kelganlar</div><div class="group">' +
          fact('Lidlar guruhidan', fl.count + ' ta') + fact('Boshqa manbadan', (fl.of_sent - fl.count) + ' ta') +
          fl.by_first_caller.map((x) => fact('☎️ ' + esc(x.name), x.vouchers + ' ta')).join('') + '</div>' +
          '<p class="note">Vaucher lid bilan F.I.Sh. bo\'yicha bog\'lanadi; ☎️ — lidga birinchi qo\'ng\'iroq qilgan xodim.</p></div>';
      }
      const nc = d.not_counted;
      html += '<p class="note">' + (nc ? esc(d.weak_label) + ': ' + nc.count + ' ta — ' + esc(d.weak_why) + '. ' : '') + (d.waiting ? '⏳ ' + esc(d.waiting) + '. ' : '') +
        'Jami ro\'yxatda ' + s.total + ' ta odam' + (s.pending ? ' · tahlil navbatida ' + s.pending + ' ta xabar' : '') +
        (s.groups.some((g) => !g.is_admin) ? ' · ⚠️ bot vaucher guruhida admin emas' : '') + '. Tizim ro\'yxati bilan solishtirish — botda /solishtir.</p>';
      return html;
    }
    async function loadVouchers(live) {
      const mine = ++cache.loads;
      const q = ['period=' + cache.vperiod];
      if (cache.vstatus) q.push('status=' + cache.vstatus);
      if (cache.vquery) q.push('q=' + encodeURIComponent(cache.vquery));
      const d = await api('api/report/vouchers?' + q.join('&'));
      if (!live() || mine !== cache.loads) return;
      cache.vouchers = d;
      const body = document.getElementById('v-body'), sub = document.getElementById('v-sub'), top = document.getElementById('v-top');
      if (!body) return;
      if (sub) sub.textContent = d.label;
      if (top) top.innerHTML = vouchersTop(d);
      body.innerHTML = vouchersBody(d);
    }
    async function renderVouchers(live) {
      $screen.innerHTML = up + '<div class="title">Vaucherlar<small id="v-sub">&nbsp;</small></div><div id="v-top">' + vouchersTop(null) + '</div>' +
        '<div class="search-box" style="margin-top:10px">' + icon('search') + '<input type="search" placeholder="' + (owner() ? 'F.I.Sh., telefon yoki JSHSHIR…' : 'F.I.Sh. bo\'yicha qidirish…') +
        '" data-search="r-vouchers" value="' + esc(cache.vquery) + '" maxlength="60" autocomplete="off"></div>' +
        '<div id="v-body" style="margin-top:10px">' + skeleton(6) + '</div>';
      await loadVouchers(live);
    }
    const reloadVouchers = () => { const mine = seq(); return loadVouchers(() => seq() === mine); };
    function voucherSheet(p) {
      cache.voucher = p;
      const digits = (p.phone || '').replace(/\D/g, '');  // qo'ng'iroq havolasi — faqat egasiga (rahbarda raqam yashirilgan)
      const phone = owner() && digits.length >= 9 && !/\*/.test(p.phone) ? '<a href="tel:' + (digits.length >= 11 ? '+' : '') + digits + '">' + esc(p.phone) + '</a>' : esc(p.phone || '');
      const facts = [['Telefon', phone], ['JSHSHIR', esc(p.pinfl || '')],
        ['Pasport', esc(p.passport || '')], ['Vaucher №', esc(p.voucher_no || '')], ['Kurs', esc(p.course || '')], ['Tuman', esc(p.district || '')],
        ['Mahalla', esc(p.mahalla || '')], ['Yubordi', esc(p.sent_by || '') + (p.sent_at ? ' · ' + esc(p.sent_at) : '')], ['Shu davrda', esc(p.in_period || '')]]
        .filter((f) => f[1]);
      let html = '<h3 class="sheet-title">' + esc(p.name) + '</h3><p class="sheet-sub">' + esc(p.status) + (p.status_at ? ' · ' + esc(p.status_at) : '') + '</p>' +
        '<div class="group">' + facts.map((f) => fact(f[0], f[1])).join('') + '</div>';
      if (p.note) html += '<div class="section"><div class="section-h">Izoh</div><div class="group"><div class="pre-text">' + esc(p.note) + '</div></div></div>';
      if (p.lead) {
        html += '<div class="section"><div class="section-h">Lidlar guruhida</div><div class="group">' + fact('Lid tushgan', esc(p.lead.lead_at || '')) +
          (p.lead.lead_course ? fact('Kurs', esc(p.lead.lead_course)) : '') + fact('Birinchi qo\'ng\'iroq', esc(p.lead.first_called_by || '')) + '</div></div>';
      }
      html += '<div class="btn-row">' + (p.link ? '<button class="btn secondary" data-action="rv-link" data-kind="voucher">' + icon('external') + 'Xabarni ochish</button>' : '') +
        (p.lead && p.lead.lead_link ? '<button class="btn ghost" data-action="rv-link" data-kind="lead">' + icon('external') + 'Lid posti</button>' : '') + '</div>';
      openSheet(html);
    }

    // ---------------------------------------------------------- REKLAMA (faqat egasi)
    function adPeriod(p, main) {
      const part = (label, n, cost) => '<span>' + label + ' <b>' + n + '</b>' + (cost ? ' · ' + esc(cost) : '') + '</span>';
      return '<div class="adrow"><div class="top"><b>' + esc(p.label) + '</b><span class="sum">' + esc(p.spend_text) + '</span></div><div class="status-line">' +
        part('Meta lid', p.meta_leads, p.cost_per_meta_lead_text) + part('guruhga', p.our_leads, p.cost_per_our_lead_text) +
        part(esc(main ? main.emoji : '👍'), p.main_result, p.cost_per_main_result_text) +
        (p.vouchers == null ? '' : part('📄', p.vouchers, p.cost_per_voucher_text)) + '</div></div>';
    }
    function segmentsHtml(d) {
      if (d.error) return '<div class="callout warn">' + icon('alert') + '<div>' + esc(d.error) + '</div></div>';
      if (!d.groups.length) return '<div class="group">' + emptyState('users', 'Kesimlar yo\'q', 'Bu davrda Meta kesim ma\'lumotini bermadi yoki reklama ishlamagan.') + '</div>';
      return d.groups.map((g) => '<div class="date-h">' + esc(g.label) + (g.kind === 'hour' ? ' · kabinet vaqti, 3 soatlik' : '') + '</div><div class="group">' +
        g.items.map((x) => '<div class="hbar seg-row"><span class="name" title="' + esc(x.segment) + '">' + esc(x.segment) + '</span><span class="track"><i style="width:' + Math.max(2, x.share) + '%"></i></span>' +
          '<span class="num">' + x.meta_leads + ' lid · ' + esc(x.cost_text) + (x.best ? ' ✅' : x.worst ? ' 🔻' : '') + '</span></div>').join('') +
        (g.more ? '<div class="hist"><span>… va yana ' + g.more + ' ta</span><span></span></div>' : '') + '</div>').join('') +
        '<p class="note">Chiziq — sarf ulushi; ✅ eng arzon, 🔻 eng qimmat lid (kamida ' + d.min_leads + ' lidli kesimlar orasida). Faqat Meta ma\'lumoti: guruhga tushgan lid va «keladi» kesimga bo\'linmaydi.</p>';
    }
    async function loadSegments(live) {
      const box = document.getElementById('ads-seg');
      if (!box) return;
      const mine = ++cache.loads;
      box.innerHTML = skeleton(3);
      let d;
      try { d = await api('api/report/ads/segments?days=' + cache.segDays); } catch (e) { d = { error: e.message, groups: [] }; }
      if (!live() || mine !== cache.loads) return;
      const again = document.getElementById('ads-seg');
      if (again) again.innerHTML = segmentsHtml(d);
    }
    async function renderAds(live) {
      $screen.innerHTML = up + '<div class="title">Reklama</div>' + skeleton(6);
      const d = await api('api/report/ads');
      if (!live()) return;
      cache.ads = d;
      const acc = d.account;
      let html = up + '<div class="title">Reklama<small>' + (acc ? '«' + esc(acc.name) + '» · ' + esc(acc.status) + ' · ' + esc(acc.currency) : 'Lid oqimi va Meta Ads') + '</small></div>';
      html += '<div class="callout">' + icon(d.alerts ? 'bell' : 'info') + '<div>' + esc(plain(d.watch).replace(' (yoqish: /reklama yoq)', '')) +
        (d.alerts ? '' : ' — yoqish: Yana → Sozlamalar → Reklama nazorati') + '</div></div>';
      if (!d.connected) {
        html += '<div class="group" style="margin-top:12px">' + emptyState('megaphone', 'Meta Ads ulanmagan', d.problem ? 'Sozlamada xato: ' + d.problem
          : 'Ulansa: kunlik sarf, lid, «keladi» va vaucher narxi, kampaniyalar, kimga arzon, rad etilgan reklamalar.') + '</div>' +
          '<p class="note">Ulash: Admin → Sozlamalar → Meta Ads (token va kabinet ID), keyin botni qayta ishga tushiring. Yo\'riqnoma — Yana → Sozlamalar → Meta Ads.</p>';
        $screen.innerHTML = html;
        return;
      }
      if (d.error) {
        $screen.innerHTML = html + '<div class="callout warn" style="margin-top:10px">' + icon('alert') + '<div>' + esc(d.error) + '</div></div>';
        return;
      }
      if (acc && !acc.active) html += '<div class="callout warn" style="margin-top:10px">' + icon('alert') + '<div>Kabinet faol emas (' + esc(acc.status) + ') — reklama ko\'rsatilmayapti.</div></div>';
      if (acc && acc.cap_used != null && acc.cap_used >= 90) html += '<div class="callout warn" style="margin-top:10px">' + icon('alert') + '<div>Xarajat chegarasining ' + acc.cap_used + '% i ishlatildi.</div></div>';
      html += '<div class="section"><div class="section-h">Sarf va natija</div><div class="group">' + d.periods.map((p) => adPeriod(p, d.main)).join('') + '</div>' +
        '<p class="note">Meta lid — forma to\'ldirilgani; guruhga — lidlar guruhiga tushgani; ' + esc(d.main ? d.main.emoji + ' ' + d.main.label : 'asosiy natija') +
        ' va 📄 vaucher — shu kunlarda tushgan lidlardan. Yonida — bittasining narxi.</p></div>';
      if (d.problems.length) {
        html += '<div class="section"><div class="section-h">⚠️ Muammoli reklamalar · ' + d.problems.length + '</div><div class="group">' +
          d.problems.map((p) => '<div class="hist ev"><span><b>' + esc(p.name) + '</b> — ' + esc(p.level) + (p.issue ? '<div class="quote plain">' + esc(p.issue) + '</div>' : '') + '</span><span>' + esc(p.status) + '</span></div>').join('') + '</div></div>';
      }
      if (d.campaigns.length) {
        html += '<div class="section"><div class="section-h">Kampaniyalar · 7 kun</div><div class="group">' +
          d.campaigns.map((c) => '<div class="hist"><span>' + esc(c.name) + '</span><span>' + esc(c.spend_text) + ' · ' + c.meta_leads + ' lid' + (c.cost_text ? ' · ' + esc(c.cost_text) : '') + '</span></div>').join('') + '</div></div>';
      }
      html += '<div class="section"><div class="section-h">Kimga arzon · Meta lid narxi</div><div class="seg" role="tablist">' + SEG_DAYS.map((n) => '<button role="tab" aria-selected="' + (n === cache.segDays) +
        '" class="' + (n === cache.segDays ? 'on' : '') + '" data-action="ra-days" data-days="' + n + '">' + n + ' kun</button>').join('') + '</div><div id="ads-seg" style="margin-top:4px"></div></div>';
      if (d.tz_note) html += '<p class="note">' + esc(d.tz_note) + '.</p>';
      html += '<p class="note">Bot reklamani o\'zgartirmaydi — faqat o\'qiydi. Ma\'lumot 10 daqiqada bir yangilanadi; batafsil savollar — AI suhbatida («qaysi yoshda lid arzon?»).</p>';
      $screen.innerHTML = html;
      await loadSegments(live);
    }

    // ---------------------------------------------------------- hodisalar
    async function post(path, body) {
      const r = await api(path, { method: 'POST', body: body || {} });
      notify('success');
      if (r.message) toast(r.message);
      return r;
    }
    const actions = {
      'rl-tab': (el) => { cache.qview = 'active'; cache.backlog = false; location.hash = el.dataset.tab === 'queue' ? '#r-leads/queue' : '#r-leads'; },
      'rl-day': (el) => { cache.backlog = false; location.hash = '#r-leads/' + el.dataset.day; },
      'rl-backlog': (el) => { cache.backlog = el.dataset.on === '1'; cache.status = ''; reloadLeads().catch((e) => toast(e.message)); },
      'rl-filter': (el) => { cache.status = el.dataset.key || ''; pick(el); reloadLeads().catch((e) => toast(e.message)); },
      'rl-open': (el) => guard(() => leadSheet(el.dataset.id)),
      'rl-link': () => openLink((cache.lead || {}).link),
      'rl-mark': (el) => guard(async () => {
        const d = cache.lead;
        if (!d) return;
        const status = el.dataset.status || null;
        if (status && status === d.mine) { closeSheet(); return; }
        await post('api/report/leads/' + d.id + '/status', { status });
        refreshAfterLead();
      }),
      'rl-drop': (el) => guard(async () => {
        await api('api/report/callbacks/' + el.dataset.id, { method: 'DELETE' });
        notify('success');
        toast('Navbatdan olib tashlandi');
        refreshAfterLead();
      }),
      'rl-remind': () => guard(async () => { toast('Yuborilmoqda…'); await post('api/report/leads/remind'); }),
      'rl-share': () => shareBot(),
      'rl-qview': (el) => { cache.qview = el.dataset.key === 'stale' ? 'stale' : 'active'; pick(el); rerender(); },
      'rm-go': (el) => { cache.viaHub = true; location.hash = '#' + el.dataset.to; },
      'rm-up': () => { if (cache.viaHub) { cache.viaHub = false; history.back(); } else location.replace('#r-more'); },
      'rm-journal': () => guard(async () => { toast('Kundalik tayyorlanmoqda…'); await post('api/report/actions/journal'); }),
      'rm-advice': () => adviceSheet(),
      'rm-advice-go': (el) => guard(async () => {
        await post('api/report/actions/advice', { when: el.dataset.when });
        closeSheet();
        if (state.route === 'r-more') rerender();
      }),
      'rm-excel': () => excelSheet(),
      'rv-period': (el) => { cache.vperiod = el.dataset.key; pick(el); reloadVouchers().catch((e) => toast(e.message)); },
      'rv-status': (el) => { cache.vstatus = el.dataset.key || ''; pick(el); reloadVouchers().catch((e) => toast(e.message)); },
      'rv-open': (el) => { const p = ((cache.vouchers || {}).people || [])[Number(el.dataset.i)]; if (p) voucherSheet(p); },
      'rv-link': (el) => { const p = cache.voucher || {}; openLink(el.dataset.kind === 'lead' ? (p.lead || {}).lead_link : p.link); },
      'ra-days': (el) => {
        cache.segDays = Number(el.dataset.days) || SEG_DAYS[0];
        pick(el);
        const mine = seq();
        loadSegments(() => seq() === mine).catch((e) => toast(e.message));
      },
    };
    const forms = {
      'rm-excel': (fd) => guard(async () => {
        toast('Tayyorlanmoqda…');
        await post('api/report/actions/excel', { from: fd.get('from'), to: fd.get('to') });
        closeSheet();
      }),
    };
    let timer = null;
    function input(t) {  // qidiruv: yozib bo'lgach bir marta so'raladi (maydon qayta chizilmaydi — fokus joyida)
      const kind = t.dataset.search;
      if (kind !== 'r-leads' && kind !== 'r-vouchers') return;
      clearTimeout(timer);
      timer = setTimeout(() => {
        const text = t.value.trim();
        if (kind === 'r-leads') { cache.query = text; reloadLeads().catch((e) => toast(e.message)); }
        else { cache.vquery = text; reloadVouchers().catch((e) => toast(e.message)); }
      }, 350);
    }
    function openLeads(day, status) {  // «Bugun» ekranidan: shu kun, tanlangan filtr bilan
      cache.status = status || '';
      cache.query = '';
      cache.backlog = false;
      location.hash = '#r-leads' + (day ? '/' + day : '');
    }

    return {
      actions, forms, input, openLeads, up, reachCallout,
      render: { 'r-leads': renderLeads, 'r-more': renderMore, 'r-vouchers': renderVouchers, 'r-ads': renderAds },
    };
  };
})();
