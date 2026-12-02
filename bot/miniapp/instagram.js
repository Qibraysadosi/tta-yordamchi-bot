/* TTA Yordamchi Mini App — «Instagram» bo'limi (v1.21, faqat bot egasi). API: bot/reports/igapi.py
   Ma'lumot TTA Instagram botidan: suhbatlar, bot bilmagan savollar (❓), lidlar, avto-javob.
   app.js uni window.TTAInsta(App) bilan ulaydi: ekranlar, tugma amallari, formalar va tumbler shu yerda. */
(function () {
  'use strict';
  const AVATAR = ['#c026d3', '#db2777', '#e11d48', '#ea580c', '#d97706', '#7c3aed', '#4f46e5', '#0891b2'];
  const AUTHOR = { bot: 'Bot', operator: 'Operator', history: 'Eski yozishma', customer: 'Mijoz' };

  window.TTAInsta = function (A) {
    const { api, esc, row, chev, emptyState, skeleton, openSheet, closeSheet, toast, notify, guard, state, rerender } = A;
    const icon = window.icon;
    const $screen = document.getElementById('screen');
    const cache = { chatKind: 'waiting' };

    const TABS = [
      { id: 'ig-home', label: 'Umumiy', icon: 'chart' },
      { id: 'ig-chats', label: 'Suhbatlar', icon: 'chat' },
      { id: 'ig-ask', label: 'Savollar', icon: 'comment' },
      { id: 'ig-leads', label: 'Lidlar', icon: 'users' },
    ];

    // ---------------------------------------------------------- yordamchilar
    function avatar(name) {
      let h = 0;
      for (const ch of String(name)) h = (h * 31 + ch.codePointAt(0)) >>> 0;
      const letter = (String(name).replace(/^@/, '').trim()[0] || '?').toUpperCase();
      return '<span class="avatar" style="background:' + AVATAR[h % AVATAR.length] + '">' + esc(letter) + '</span>';
    }
    function hbar(name, count, max, num) {
      return '<div class="hbar"><span class="name">' + esc(name) + '</span><span class="track"><i style="width:' +
        Math.max(2, count / Math.max(max, 1) * 100) + '%"></i></span><span class="num">' + esc(num == null ? count : num) + '</span></div>';
    }
    function tile(k, v, to) {
      const attrs = to ? ' data-action="ig-go" data-to="' + to + '" role="button"' : '';
      return '<div class="stat-tile"' + attrs + '><div class="k">' + esc(k) + '</div><div class="v">' + esc(v) + '</div></div>';
    }
    function title(text) { return '<div class="title">' + esc(text) + '</div>'; }
    function failed(e) {
      return emptyState('alert', 'Instagram boti javob bermadi', e.message || 'Birozdan keyin qayta oching.');
    }

    // ---------------------------------------------------------- UMUMIY
    async function renderHome(live) {
      $screen.innerHTML = title('Instagram') + skeleton(5);
      let d;
      try { d = await api('api/ig/overview'); } catch (e) { if (live()) $screen.innerHTML = title('Instagram') + failed(e); return; }
      if (!live()) return;
      cache.overview = d;
      const t = d.today;
      const stateChip = d.paused ? '<span class="chip off">⏸ Avto-javob to\'xtatilgan</span>'
        : d.budget_exceeded ? '<span class="chip off">⚠️ Claude limiti tugagan</span>' : '<span class="chip">▶️ Avto-javob yoqiq</span>';
      let html = '<div class="hero ig"><div class="hello">' + (d.account ? '@' + esc(String(d.account).replace(/^@/, '')) : 'Instagram') + ' · so\'nggi 24 soat</div>' +
        '<div class="big">' + t.active_conversations + ' <small>ta suhbat</small></div>' +
        '<div class="chips">' + stateChip + '<span class="chip">yangi <b>' + t.new_conversations + '</b></span>' +
        '<span class="chip">mijoz xabari <b>' + t.user_messages + '</b></span></div>' +
        '<div class="foot"><div class="stat"><div class="k">Lidlar</div><div class="v">' + t.leads + '</div></div>' +
        '<div class="stat"><div class="k">Bot javobi</div><div class="v">' + t.bot_messages + '</div></div>' +
        '<div class="stat"><div class="k">Operator</div><div class="v">' + t.operator_messages + '</div></div></div></div>';
      html += '<div class="stats" style="margin-top:12px">' + tile('❓ Savollar', d.questions, 'ig-ask') + tile('⏳ Javob kutyapti', d.unanswered, 'ig-chats') +
        tile('💭 Kommentlar', t.comments) + '</div>';
      html += '<div class="section"><div class="section-h">Boshqaruv</div><div class="group">' +
        '<label class="row"><span class="tile chat">' + icon('power') + '</span><span class="body"><div class="label">Avto-javob</div>' +
        '<div class="sub">' + (d.paused ? 'to\'xtatilgan' + (d.waiting ? ' · ' + d.waiting + ' ta mijoz kutyapti' : '') : 'bot DM va kommentlarga o\'zi javob beradi') + '</div></span>' +
        '<span class="switch"><input type="checkbox" data-igtoggle="pause"' + (d.paused ? '' : ' checked') + '><span></span></span></label>' +
        '</div><p class="note">To\'xtatilsa, bot yozmaydi; kelgan xabarlar navbatda qoladi. Yoqqanda Instagram botining o\'zi ularga javob berishni taklif qiladi.</p></div>';
      const days = d.days || [];
      if (days.length) {
        const max = Math.max(...days.map((x) => x.conversations), 1);
        html += '<div class="section"><div class="section-h">14 kun · suhbat va lid</div><div class="group" style="padding:10px 14px">' +
          days.slice().reverse().map((x) => hbar(x.label, x.conversations, max, x.conversations + ' · ' + x.leads + ' lid')).join('') + '</div></div>';
      }
      if (d.statuses && d.statuses.length) {
        const max = Math.max(...d.statuses.map((s) => s.count), 1);
        html += '<div class="section"><div class="section-h">Lidlar holati · 30 kun</div><div class="group" style="padding:10px 14px">' +
          d.statuses.map((s) => hbar(s.label, s.count, max)).join('') + '</div></div>';
      }
      (d.alerts || []).forEach((a) => { html += '<p class="note">⚠️ ' + esc(a) + '</p>'; });
      html += '<p class="note">Jami: ' + d.conversations_total + ' ta suhbat, ' + d.leads_total + ' ta lid' + (d.version ? ' · Instagram boti v' + esc(d.version) : '') + '</p>';
      $screen.innerHTML = html;
    }

    // ---------------------------------------------------------- SUHBATLAR
    async function renderChats(live) {
      if (state.param) return renderChat(live, state.param);
      const kind = cache.chatKind;
      const seg = '<div class="seg"><button class="' + (kind === 'waiting' ? 'on' : '') + '" data-action="ig-kind" data-kind="waiting">⏳ Javob kutyapti</button>' +
        '<button class="' + (kind === 'all' ? 'on' : '') + '" data-action="ig-kind" data-kind="all">Hammasi</button></div>';
      $screen.innerHTML = title('Suhbatlar') + seg + skeleton(5);
      let d;
      try { d = await api('api/ig/chats?kind=' + kind); } catch (e) { if (live()) $screen.innerHTML = title('Suhbatlar') + seg + failed(e); return; }
      if (!live()) return;
      if (!d.items.length) {
        $screen.innerHTML = title('Suhbatlar') + seg + '<div class="group" style="margin-top:12px">' +
          emptyState('check', kind === 'waiting' ? 'Hamma javob olgan' : 'Suhbat yo\'q', kind === 'waiting' ? 'Javob kutayotgan mijoz yo\'q.' : 'Instagram\'da hali yozishma bo\'lmagan.') + '</div>';
        return;
      }
      $screen.innerHTML = title('Suhbatlar') + seg + '<div class="group" style="margin-top:12px">' + d.items.map((c) => {
        const badges = (c.waiting && kind === 'waiting' ? '<span class="badge warn">' + esc(c.ago || 'kutyapti') + '</span>' : '') +
          (c.human ? '<span class="badge lead">operator</span>' : '') + (c.lead ? '<span class="badge ok">lid</span>' : '') +
          (c.blocked ? '<span class="badge bad">blok</span>' : '');
        return '<button class="row" data-action="ig-chat" data-id="' + esc(c.id) + '">' + avatar(c.title) +
          '<span class="body"><div class="label">' + esc(c.title) + badges + '</div><div class="sub">' +
          (c.last_role === 'assistant' ? '↪ ' : '') + esc(c.last || '—') + '</div></span><span class="sub" style="flex:none;margin-left:8px">' + esc(c.when.slice(6) || '') + '</span></button>';
      }).join('') + '</div>';
    }

    async function renderChat(live, id) {
      const back = '<button class="back" data-action="back">' + icon('chevronLeft') + 'Suhbatlar</button>';
      $screen.innerHTML = back + skeleton(6);
      let d;
      try { d = await api('api/ig/chats/' + encodeURIComponent(id)); } catch (e) { if (live()) $screen.innerHTML = back + failed(e); return; }
      if (!live()) return;
      cache.chat = d;
      let html = back + '<div class="title">' + esc(d.title) + '</div>';
      if (d.name && d.name !== d.title) html += '<p class="note" style="margin-top:-6px">' + esc(d.name) + '</p>';
      if (d.human) {
        html += '<div class="group">' + row('chat', 'user', 'Operator rejimi', 'bot ' + esc(d.human_until || '') + ' gacha jim' + (d.operator ? ' · ' + esc(d.operator) : ''),
          '<span class="badge">qaytarish</span>', 'ig-resume', 'data-id="' + esc(d.id) + '"') + '</div>';
      }
      if (d.lead) {
        const L = d.lead;
        html += '<div class="section"><div class="section-h">Lid</div><div class="group" style="padding:10px 14px">' +
          [['Ismi', L.name], ['Telefon', L.phone], ['Kurs', L.course], ['Tuman', L.district], ['Yoshi', L.age]].filter((x) => x[1])
            .map((x) => '<div class="sub" style="padding:2px 0"><b>' + esc(x[0]) + ':</b> ' + esc(x[1]) + '</div>').join('') + '</div></div>';
      }
      html += '<div class="msgs" style="margin-top:12px">' + (d.messages.length ? d.messages.map((m) =>
        '<div class="msg ' + (m.mine ? 'user' : 'assistant') + '"><span class="ig-meta">' + esc(AUTHOR[m.author] || m.author) + ' · ' + esc(m.time) + '</span>' +
        esc(m.text) + '</div>').join('') : emptyState('chat', 'Xabar yo\'q', '')) + '</div>';
      html += '<div class="sticky-bottom"><form class="ask" data-form="ig-send" style="margin-top:0"><input type="hidden" name="id" value="' + esc(d.id) + '">' +
        '<textarea name="text" rows="1" maxlength="2000" placeholder="Mijozga yozish…" required></textarea>' +
        '<button class="btn-icon" aria-label="Yuborish">' + icon('send') + '</button></form></div>';
      $screen.innerHTML = html;
      const msgs = $screen.querySelector('.msgs');
      if (msgs && msgs.lastElementChild) msgs.lastElementChild.scrollIntoView({ block: 'end' });
    }

    // ---------------------------------------------------------- SAVOLLAR
    async function renderAsk(live) {
      $screen.innerHTML = title('Savollar') + skeleton(4);
      let d;
      try { d = await api('api/ig/questions'); } catch (e) { if (live()) $screen.innerHTML = title('Savollar') + failed(e); return; }
      if (!live()) return;
      cache.questions = d.items;
      if (!d.items.length) {
        $screen.innerHTML = title('Savollar') + '<div class="group">' + emptyState('check', 'Ochiq savol yo\'q', 'Bot bilmagan savol kelsa, shu yerda ko\'rinadi.') + '</div>';
        return;
      }
      $screen.innerHTML = title('Savollar') + '<p class="note" style="margin-top:-4px">Bot javob bera olmagan savollar. Javobingiz mijozga yuboriladi va bot uni eslab qoladi (bilimlar bazasiga qo\'shiladi).</p>' +
        d.items.map((q) => '<div class="group ig-q"><div class="ig-q-head">' + avatar(q.who) + '<b>' + esc(q.who) + '</b><span class="badge warn">' + q.minutes + ' daq</span></div>' +
          '<div class="ig-q-text">' + esc(q.question) + '</div>' +
          (q.context ? '<details class="ig-q-ctx"><summary>Suhbat konteksti</summary><div class="pre-text">' + esc(q.context) + '</div></details>' : '') +
          '<div class="btn-row"><button class="btn" data-action="ig-answer" data-id="' + q.id + '">' + icon('send') + 'Javob</button>' +
          '<button class="btn secondary" data-action="ig-handoff" data-id="' + q.id + '">Operatorga</button>' +
          '<button class="btn danger" data-action="ig-dismiss" data-id="' + q.id + '" style="flex:0 0 52px" aria-label="O\'tkazib yuborish">' + icon('x') + '</button></div></div>').join('');
    }

    // ---------------------------------------------------------- LIDLAR
    async function renderLeads(live) {
      $screen.innerHTML = title('Lidlar') + skeleton(5);
      let d;
      try { d = await api('api/ig/leads'); } catch (e) { if (live()) $screen.innerHTML = title('Lidlar') + failed(e); return; }
      if (!live()) return;
      cache.leads = d;
      if (!d.items.length) {
        $screen.innerHTML = title('Lidlar') + '<div class="group">' + emptyState('users', 'Hali lid yo\'q', 'Bot telefon raqam olgan mijozlar shu yerda ko\'rinadi.') + '</div>';
        return;
      }
      const tone = (code) => code === 'new' ? 'warn' : ['coming', 'enrolled'].includes(code) ? 'ok' : ['refused', 'invalid'].includes(code) ? 'bad' : '';
      $screen.innerHTML = title('Lidlar') + '<p class="note" style="margin-top:-4px">So\'nggi 100 ta. Holat Instagram guruhidagi kartochkada ham yangilanadi.</p>' +
        '<div class="group">' + d.items.map((x) => '<button class="row" data-action="ig-lead" data-id="' + x.id + '">' + avatar(x.name || x.instagram) +
          '<span class="body"><div class="label">' + esc(x.name || '—') + '<span class="badge ' + tone(x.status) + '">' + esc(x.status_label) + '</span>' +
          (x.repeat ? '<span class="badge">takror</span>' : '') + '</div><div class="sub">' + esc([x.phone, x.course, x.district].filter(Boolean).join(' · ')) +
          '</div></span><span class="sub" style="flex:none;margin-left:8px">' + esc(x.time) + '</span></button>').join('') + '</div>';
    }

    function leadSheet(x) {
      const d = cache.leads;
      const facts = [['Telefon', x.phone ? '<a href="tel:' + esc(x.phone.replace(/[^+\d]/g, '')) + '">' + esc(x.phone) + '</a>' : ''], ['Kurs', esc(x.course)],
        ['Tuman', esc(x.district)], ['Yoshi', esc(x.age)], ['Instagram', esc(x.instagram)], ['Izoh', esc(x.note)], ['Vaqti', esc(x.time)],
        ['Belgiladi', esc(x.status_by)]].filter((f) => f[1]);
      openSheet('<h3 class="sheet-title">' + esc(x.name || 'Lid') + '</h3><p class="sheet-sub">' + esc(x.status_label) + '</p>' +
        '<div class="group" style="padding:10px 14px">' + facts.map((f) => '<div class="sub" style="padding:3px 0"><b>' + f[0] + ':</b> ' + f[1] + '</div>').join('') + '</div>' +
        '<div class="section"><div class="section-h">Holatni belgilash</div><div class="group">' +
        d.statuses.filter((s) => s.code !== 'new').map((s) => '<button class="row no-tile" data-action="ig-status" data-id="' + x.id + '" data-status="' + esc(s.code) + '">' +
          '<span class="body"><div class="label">' + esc(s.label) + '</div></span>' + (s.code === x.status ? icon('check', 'chev') : '') + '</button>').join('') + '</div></div>' +
        (x.ig_user_id ? '<div class="btn-row"><button class="btn secondary" data-action="ig-chat" data-id="' + esc(x.ig_user_id) + '">' + icon('chat') + 'Suhbatni ochish</button></div>' : ''));
    }

    // ---------------------------------------------------------- amallar
    async function post(path, body, done) {
      const r = await api(path, { method: 'POST', body: body || {} });
      notify('success');
      toast(r.message || done || 'Bajarildi');
      return r;
    }
    const actions = {
      'ig-go': (el) => { location.hash = '#' + el.dataset.to; },
      'ig-kind': (el) => { cache.chatKind = el.dataset.kind === 'all' ? 'all' : 'waiting'; rerender(); },
      'ig-chat': (el) => { closeSheet(true); location.hash = '#ig-chats/' + encodeURIComponent(el.dataset.id); },
      'ig-resume': (el) => guard(async () => { await post('api/ig/chats/' + encodeURIComponent(el.dataset.id) + '/resume', {}, 'Bot qaytdi'); rerender(); }),
      'ig-answer': (el) => {
        const q = (cache.questions || []).find((x) => String(x.id) === el.dataset.id);
        if (!q) return;
        openSheet('<h3 class="sheet-title">Javob · ' + esc(q.who) + '</h3><p class="sheet-sub">' + esc(q.question) + '</p>' +
          '<form data-form="ig-answer"><input type="hidden" name="id" value="' + q.id + '"><div class="field"><label>Javobingiz</label>' +
          '<textarea name="text" maxlength="2000" required placeholder="Mijozga yuboriladi va bot eslab qoladi"></textarea></div>' +
          '<div class="btn-row"><button class="btn">' + icon('send') + 'Yuborish</button></div></form>');
      },
      'ig-handoff': (el) => guard(async () => { await post('api/ig/questions/' + el.dataset.id + '/handoff', {}, 'Operatorga uzatildi'); rerender(); }),
      'ig-dismiss': (el) => guard(async () => { await post('api/ig/questions/' + el.dataset.id + '/dismiss', {}, 'O\'tkazib yuborildi'); rerender(); }),
      'ig-lead': (el) => { const x = ((cache.leads || {}).items || []).find((l) => String(l.id) === el.dataset.id); if (x) leadSheet(x); },
      'ig-status': (el) => guard(async () => { await post('api/ig/leads/' + el.dataset.id + '/status', { status: el.dataset.status }, 'Saqlandi'); closeSheet(); rerender(); }),
    };
    const forms = {
      'ig-send': (fd) => guard(async () => {
        const text = String(fd.get('text') || '').trim();
        if (!text) return;
        await post('api/ig/chats/' + encodeURIComponent(fd.get('id')) + '/send', { text }, 'Yuborildi');
        rerender();
      }),
      'ig-answer': (fd) => guard(async () => {
        const text = String(fd.get('text') || '').trim();
        if (!text) return;
        await post('api/ig/questions/' + fd.get('id') + '/answer', { text }, 'Javob yuborildi');
        closeSheet();
        rerender();
      }),
    };
    function change(t) {
      if (t.dataset.igtoggle !== 'pause') return;
      const paused = !t.checked;
      guard(async () => {
        const r = await api('api/ig/pause', { method: 'POST', body: { paused } });
        notify(paused ? 'warning' : 'success');
        toast(r.message + (r.waiting ? ' · ' + r.waiting + ' ta mijoz kutyapti — Instagram botida /davom' : ''));
        rerender();
      }).then((ok) => { if (!ok) t.checked = !t.checked; });
    }

    return {
      tabs: TABS, actions, forms, change,
      render: { 'ig-home': renderHome, 'ig-chats': renderChats, 'ig-ask': renderAsk, 'ig-leads': renderLeads },
    };
  };
})();
