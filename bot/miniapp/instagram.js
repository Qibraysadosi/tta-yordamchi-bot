/* TTA Yordamchi Mini App — «Instagram» bo'limi (v1.21, faqat bot egasi). API: bot/reports/igapi.py
   Ma'lumot TTA Instagram botidan: suhbatlar, bot bilmagan savollar (❓), lidlar, avto-javob.
   v1.25: javob navbati (davom ettirish, limit), bloklash, lidlar Excel fayli va «Bot» ekrani — o'qitish suhbati,
   sinov suhbati (javobni tuzatish), takliflar, bilimlar bazasi, hisobot, AI tahlil, maslahatchi, Instagram botining
   sozlamalari, tekshiruv, loglar, zaxira nusxa.
   app.js uni window.TTAInsta(App) bilan ulaydi: ekranlar, tugma amallari, formalar va tumbler shu yerda. */
(function () {
  'use strict';
  const AVATAR = ['#c026d3', '#db2777', '#e11d48', '#ea580c', '#d97706', '#7c3aed', '#4f46e5', '#0891b2'];
  const AUTHOR = { bot: 'Bot', operator: 'Operator', history: 'Eski yozishma', customer: 'Mijoz' };
  const PERIODS = [[24, 'So\'nggi 24 soat'], [168, 'So\'nggi 7 kun'], [720, 'So\'nggi 30 kun']];
  const DAYS = [7, 14, 30];
  const EXCEL_DAYS = [[7, 'So\'nggi 7 kun'], [30, 'So\'nggi 30 kun'], [90, 'So\'nggi 90 kun'], [365, 'So\'nggi 1 yil']];
  const COACH_KINDS = { manual: 'so\'rov bo\'yicha', daily: 'kunlik', weekly: 'haftalik' };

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
      { id: 'ig-bot', label: 'Bot', icon: 'sparkles' },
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
    // Eslatma: buttons — [amal, yozuv, qo'shimcha atribut, ko'rinish]
    function callout(warn, text, buttons) {
      return '<div class="callout' + (warn ? ' warn' : '') + '" style="margin-top:10px">' + icon(warn ? 'alert' : 'info') + '<div>' + esc(text) +
        (buttons && buttons.length ? '<div class="callout-actions">' + buttons.map((b) => '<button class="btn small ' + (b[3] || 'secondary') +
          '" data-action="' + b[0] + '" ' + (b[2] || '') + '>' + esc(b[1]) + '</button>').join('') + '</div>' : '') + '</div></div>';
    }
    function textSheet(heading, sub, text) {  // uzun matn (hisobot, tekshiruv, sinov natijasi)
      openSheet('<h3 class="sheet-title">' + esc(heading) + '</h3>' + (sub ? '<p class="sheet-sub">' + esc(sub) + '</p>' : '') +
        '<div class="group"><div class="pre-text" id="ig-text">' + esc(text) + '</div></div>');
    }
    function waitSheet(heading, note) {
      return openSheet('<h3 class="sheet-title">' + esc(heading) + '</h3><p class="sheet-sub">' + esc(note) + '</p>' + skeleton(3));
    }
    function confirmSheet(heading, text, label, action, attrs, danger) {  // qaytarib bo'lmaydigan yoki ommaviy amal oldidan
      openSheet('<h3 class="sheet-title">' + esc(heading) + '</h3><p class="sheet-sub">' + esc(text) + '</p>' +
        '<div class="btn-row"><button class="btn' + (danger ? ' danger' : '') + '" data-action="' + action + '" ' + (attrs || '') + '>' + esc(label) + '</button>' +
        '<button class="btn ghost" data-action="ig-sheet-close">Bekor qilish</button></div>');
    }
    // Uzoq so'rovlar (AI javobi 10–60 soniya) umumiy «band» belgisini ushlab turmaydi — qolgan tugmalar ishlayveradi;
    // faqat shu amalning o'zi ikki marta boshlanmaydi
    const pending = new Set();
    async function slow(name, fn) {
      if (pending.has(name)) { toast('Hali bajarilmoqda — biroz kuting'); return false; }
      pending.add(name);
      try { await fn(); return true; } catch (e) { notify('error'); toast(e.message || 'Xato'); return false; } finally { pending.delete(name); }
    }
    // Kutish oynasi → natija matni. Oyna yopilgan yoki boshqa ekranga o'tilgan bo'lsa, natija ko'rsatilmaydi
    function ask(name, heading, note, sub, call, pick) {
      return slow(name, async () => {
        const sheet = waitSheet(heading, note);
        try {
          const r = await call();
          if (sheet.isConnected) textSheet(heading, sub, pick(r));
        } catch (e) {
          if (sheet.isConnected) closeSheet();
          throw e;
        }
      });
    }
    const up = '<button class="back" data-action="ig-up">' + icon('chevronLeft') + 'Bot</button>';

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
      const q = d.queue || {};
      if (q.ai_down) {  // v1.25: navbat — AI uzilishi, kunlik limit, pauzadan keyin kutayotganlar
        html += callout(true, 'AI ishlamayapti — bot hozir javob bera olmayapti' + (q.deferred ? ', navbatda ' + q.deferred + ' ta suhbat' : '') +
          '. Ulanish tiklangach o\'zi davom etadi.', [['ig-state', 'Holatni ko\'rish']]);
      }
      if (d.budget_exceeded) {
        html += callout(true, 'Bugungi javob limiti tugagan' + (q.daily_limit ? ' (' + q.replies_today + ' / ' + q.daily_limit + ')' : '') +
          ' — bot yangi xabarlarga javob bermayapti.', [['ig-budget-ask', 'Bugungi limitni olib tashlash']]);
      }
      if (!d.paused && d.waiting > 0) {
        html += callout(false, d.waiting + ' ta mijoz pauza paytida yozgan va javob kutyapti.',
          [['ig-queue', 'Javob berish', 'data-answer="1"'], ['ig-skip-ask', 'O\'tkazib yuborish', 'data-count="' + d.waiting + '"', 'ghost']]);
      }
      html += '<div class="section"><div class="section-h">Boshqaruv</div><div class="group">' +
        '<label class="row"><span class="tile chat">' + icon('power') + '</span><span class="body"><div class="label">Avto-javob</div>' +
        '<div class="sub">' + (d.paused ? 'to\'xtatilgan' + (d.waiting ? ' · ' + d.waiting + ' ta mijoz kutyapti' : '') : 'bot DM va kommentlarga o\'zi javob beradi') + '</div></span>' +
        '<span class="switch"><input type="checkbox" data-igtoggle="pause"' + (d.paused ? '' : ' checked') + '><span></span></span></label>' +
        row('history', 'refresh', 'Bot holati', q.ai_down ? 'AI ishlamayapti' : 'AI ishlayapti' + (q.replies_today ? ' · bugun ' + q.replies_today + ' ta javob' : ''), chev(), 'ig-state') +
        row('advice', 'sparkles', 'Botni o\'qitish', (d.suggestions ? d.suggestions + ' ta yangi taklif' : 'suhbat, sinov, bilimlar bazasi') +
          (d.placeholders ? ' · ' + d.placeholders + ' ta bo\'sh joy' : ''), chev(), 'ig-go', 'data-to="ig-bot"') +
        '</div><p class="note">To\'xtatilsa, bot yozmaydi; kelgan xabarlar navbatda qoladi. Yoqqanda — kutayotganlarga javob berish yoki o\'tkazib yuborishni shu yerda tanlaysiz.</p></div>';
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
      if (d.blocked) {  // v1.25
        html += callout(true, 'Bloklangan — bot bu mijozga javob bermaydi.', [['ig-block', 'Blokdan chiqarish', 'data-id="' + esc(d.id) + '" data-blocked="0"']]);
      }
      if (d.lead) {
        const L = d.lead;
        html += '<div class="section"><div class="section-h">Lid</div><div class="group" style="padding:10px 14px">' +
          [['Ismi', L.name], ['Telefon', L.phone], ['Kurs', L.course], ['Tuman', L.district], ['Yoshi', L.age]].filter((x) => x[1])
            .map((x) => '<div class="sub" style="padding:2px 0"><b>' + esc(x[0]) + ':</b> ' + esc(x[1]) + '</div>').join('') + '</div></div>';
      }
      html += '<div class="msgs" style="margin-top:12px">' + (d.messages.length ? d.messages.map((m) =>
        '<div class="msg ' + (m.mine ? 'user' : 'assistant') + '"><span class="ig-meta">' + esc(AUTHOR[m.author] || m.author) + ' · ' + esc(m.time) + '</span>' +
        esc(m.text) + '</div>').join('') : emptyState('chat', 'Xabar yo\'q', '')) +
        (d.blocked ? '' : '<button class="link-btn" data-action="ig-block-ask" data-id="' + esc(d.id) + '">Mijozni bloklash</button>') + '</div>';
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
        '<div class="tools" style="margin:10px 0"><button class="btn ghost small" data-action="ig-excel">' + icon('table') + 'Excel</button></div>' +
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

    // ---------------------------------------------------------- BOT (v1.25): o'qitish, sinov, takliflar, tahlil
    async function renderBot(live) {
      const sub = state.param;
      if (sub === 'teach') return renderTeach(live);
      if (sub === 'suggestions') return renderSuggestions(live);
      if (sub === 'knowledge') return renderKnowledge(live);
      if (sub === 'coach') return renderCoach(live);
      if (sub === 'test') return renderTest(live);
      if (sub === 'settings') return renderSettings(live);
      if (sub === 'logs') return renderLogs(live);
      cache.viaBot = false;
      $screen.innerHTML = title('Bot') + skeleton(6);
      let d;
      try { d = await api('api/ig/bot'); } catch (e) { if (live()) $screen.innerHTML = title('Bot') + failed(e); return; }
      if (!live()) return;
      cache.bot = d;
      const busy = (name) => d.busy.indexOf(name) >= 0;
      const go = (t, ic, label, text, to) => row(t, ic, label, text, chev(), 'ig-sub', 'data-to="' + to + '"');
      let html = '<div class="title">Bot<small>' + (d.account ? '@' + esc(String(d.account).replace(/^@/, '')) + ' · ' : '') + 'o\'qitish va tahlil' + '</small></div>';
      if (d.ai_down) html += callout(true, 'AI ishlamayapti — o\'qitish, sinov va tahlil hozir ishlamasligi mumkin.', [['ig-state', 'Holatni ko\'rish']]);
      html += '<div class="section"><div class="section-h">Botni o\'qitish</div><div class="group">' +
        go('advice', 'chat', 'O\'qitish suhbati', 'yozing — bot bazani o\'zi yangilaydi', 'teach') +
        go('chat', 'comment', 'Sinov suhbati', busy('tests') ? 'sinov savollari ketmoqda — chatga keladi' : 'mijoz bo\'lib yozing, javobni tuzating', 'test') +
        go('journal', 'listCheck', 'Takliflar', d.suggestions ? d.suggestions + ' ta yangi — qo\'shish yoki rad etish' : 'yangi taklif yo\'q', 'suggestions') +
        go('voucher', 'fileText', 'Bilimlar bazasi', d.placeholders ? '⚠️ ' + d.placeholders + ' ta to\'ldirilmagan joy' : 'bot shu matn asosida javob beradi', 'knowledge') +
        '</div></div>';
      html += '<div class="section"><div class="section-h">Hisobot va tahlil</div><div class="group">' +
        row('xlsx', 'chart', 'Hisobot', 'suhbatlar, lidlar, javoblar — davrni tanlang', chev(), 'ig-report') +
        row('advice', 'sparkles', 'AI tahlil', busy('analyze') ? 'tahlil ketmoqda — chatga keladi' : 'mijozlar nimani ko\'p so\'rayapti', chev(), 'ig-analyze') +
        go('group', 'users', 'Maslahatchi', busy('coach') ? 'maslahat tayyorlanmoqda — chatga keladi' : 'savdoni oshirish bo\'yicha maslahatlar', 'coach') +
        '</div><p class="note">AI tahlil va maslahat 1–3 daqiqa oladi — natija shu botning chatiga keladi. Xarajati Instagram botining hisobida.</p></div>';
      html += '<div class="section"><div class="section-h">Boshqaruv</div><div class="group">' +
        go('settings', 'sliders', 'Sozlamalar', 'limitlar, ish vaqti, model, imkoniyatlar', 'settings') +
        row('history', 'refresh', 'Tekshiruv', 'Instagram, AI va webhook ulanishlari', chev(), 'ig-diag') +
        go('logs', 'terminal', 'Loglar', 'ogohlantirish va xatolar', 'logs') +
        row('backup', 'database', 'Zaxira nusxa', 'bazadan hozir nusxa olish', chev(), 'ig-backup') +
        '</div>' + (d.version ? '<p class="note">Instagram boti v' + esc(d.version) + '</p>' : '') + '</div>';
      $screen.innerHTML = html;
    }

    function bubble(m) {
      return '<div class="msg ' + (m.mine ? 'user' : 'assistant') + '">' + (m.time ? '<span class="ig-meta">' + esc(m.time) + '</span>' : '') + esc(m.text) + '</div>';
    }
    async function renderTeach(live) {
      const fill = cache.fillOnOpen;  // «Bilimlar bazasi»dan: bo'sh joylarni to'ldirish (faqat shu ochilishda)
      cache.fillOnOpen = false;
      $screen.innerHTML = up + title('O\'qitish') + skeleton(5);
      let d;
      try { d = await api('api/ig/teach'); } catch (e) { if (live()) $screen.innerHTML = up + title('O\'qitish') + failed(e); return; }
      if (!live()) return;
      let html = up + '<div class="title">O\'qitish<small>yozganingiz bo\'yicha bot bilimlar bazasini yangilaydi</small></div>' +
        '<div class="tools"><button class="btn ghost small" data-action="ig-undo-ask">' + icon('rotate') + 'Oxirgi o\'zgarishni qaytarish</button>' +
        (d.placeholders ? '<button class="btn ghost small" data-action="ig-fill">🧩 Bo\'sh joylarni to\'ldirish · ' + d.placeholders + '</button>' : '') +
        (d.items.length ? '<button class="btn ghost small" data-action="ig-clear-ask">Tozalash</button>' : '') + '</div>';
      html += '<div class="msgs" id="ig-teach" style="margin-top:12px">' + (d.items.length ? d.items.map(bubble).join('')
        : emptyState('chat', 'Botga nimani o\'rgatamiz?', 'Masalan: «Massaj kursi 3 oy, haftada 3 marta», «Narx so\'rashsa, avval kursni aniqlashtir», «Yangi filial manzili — …».')) + '</div>';
      html += '<div class="sticky-bottom"><form class="ask" data-form="ig-teach" style="margin-top:0">' +
        '<textarea name="text" rows="1" maxlength="4000" placeholder="Botga yozing…" required></textarea>' +
        '<button class="btn-icon" type="submit" aria-label="Yuborish">' + icon('send') + '</button></form></div>';
      $screen.innerHTML = html;
      const box = document.getElementById('ig-teach');
      if (box && box.lastElementChild) box.lastElementChild.scrollIntoView({ block: 'end' });
      if (fill) teachSend(null);
    }
    // O'qitish suhbatiga xabar (text) yoki «bo'sh joylarni to'ldirish» (text = null): xabar darhol ko'rinadi, javob kelguncha — «Bot yozmoqda…»
    function teachSend(text) {
      const box = document.getElementById('ig-teach');
      const form = document.querySelector('form[data-form="ig-teach"]');
      if (!box || !form) return;
      if (pending.has('teach')) { toast('Bot hali javob yozmoqda — biroz kuting'); return; }
      const button = form.querySelector('button');
      const before = box.innerHTML;
      slow('teach', async () => {
        if (!box.querySelector('.msg')) box.innerHTML = '';
        box.insertAdjacentHTML('beforeend', bubble({ mine: true, text: text === null ? '🧩 Bo\'sh joylarni to\'ldiramiz' : text }) +
          '<div class="msg assistant typing" id="ig-typing">Bot yozmoqda…</div>');
        box.lastElementChild.scrollIntoView({ block: 'end' });
        if (text !== null) form.reset();
        button.disabled = true;
        try {
          const r = text === null ? await api('api/ig/teach/fill', { method: 'POST', body: {} })
            : await api('api/ig/teach', { method: 'POST', body: { text } });
          notify('success');
          const typing = document.getElementById('ig-typing');
          if (typing) { typing.removeAttribute('id'); typing.classList.remove('typing'); typing.textContent = r.reply; typing.scrollIntoView({ block: 'end' }); }
        } catch (e) {  // yuborilmadi: yozilgan matn maydonga qaytadi
          if (box.isConnected) { box.innerHTML = before; if (text !== null) form.elements.text.value = text; }
          throw e;
        } finally {
          button.disabled = false;
        }
      });
    }

    // ---- sinov suhbati: egasi mijoz bo'lib yozadi, javob yoqmasa — tuzatadi (bilimlar bazasi yangilanadi)
    const FIX_LINK = '<button class="btn ghost small fix" data-action="ig-test-fix">✏️ Javobni tuzatish</button>';
    const TEST_NEW = '<button class="btn ghost small" data-action="ig-test-new">' + icon('rotate') + 'Yangidan boshlash</button>';
    function botBubble(text, actions) {
      return '<div class="msg assistant">' + esc(text) + (actions && actions.length ? actions.map((a) => '<span class="ig-meta act">⚙️ ' + esc(a) + '</span>').join('') : '') + '</div>';
    }
    async function renderTest(live) {
      $screen.innerHTML = up + title('Sinov suhbati') + skeleton(5);
      let d;
      try { d = await api('api/ig/test'); } catch (e) { if (live()) $screen.innerHTML = up + title('Sinov suhbati') + failed(e); return; }
      if (!live()) return;
      const answered = d.items.length && !d.items[d.items.length - 1].mine;
      let html = up + '<div class="title">Sinov suhbati<small>mijoz bo\'lib yozing — Instagram\'ga hech narsa yuborilmaydi</small></div>' +
        '<div class="tools">' + (d.items.length ? TEST_NEW : '') +
        '<button class="btn ghost small" data-action="ig-tests-ask">🧪 Sinov savollari</button></div>';
      html += '<div class="msgs" id="ig-test" style="margin-top:12px">' + (d.items.length ? d.items.map((m) => m.mine ? bubble(m) : botBubble(m.text)).join('') + (answered ? FIX_LINK : '')
        : emptyState('comment', 'Bot qanday javob berishini sinang', 'Mijoz yozadigan savolni yozing: «Massaj kursi qancha turadi?», «Manzilingiz qayerda?». Javob yoqmasa — «Javobni tuzatish».')) +
        (cache.testNote ? '<div class="callout" id="ig-test-note" style="margin-top:6px">' + icon('info') + '<div><b>Tuzatish qabul qilindi</b><div class="pre-line">' + esc(cache.testNote) + '</div></div></div>' : '') + '</div>';
      cache.testNote = '';
      html += '<div class="sticky-bottom"><form class="ask" data-form="ig-test" style="margin-top:0">' +
        '<textarea name="text" rows="1" maxlength="2000" placeholder="Mijoz sifatida yozing…" required></textarea>' +
        '<button class="btn-icon" type="submit" aria-label="Yuborish">' + icon('send') + '</button></form></div>';
      $screen.innerHTML = html;
      const box = document.getElementById('ig-test');
      if (box && box.lastElementChild) box.lastElementChild.scrollIntoView({ block: 'end' });
    }

    // ---- Instagram botining sozlamalari
    function settingsHtml(d) {
      return d.groups.map((g) => '<div class="section"><div class="section-h">' + esc(g.name) + '</div><div class="group">' + g.items.map((x) => {
        const changed = x.changed ? 'o\'zgartirilgan · standart: ' + esc(x.default || '—') : '';
        if (x.kind === 'bool') {
          return '<label class="row no-tile set"><span class="body"><div class="label">' + esc(x.label) + '</div>' + (changed ? '<div class="sub">' + changed + '</div>' : '') +
            '</span><span class="switch"><input type="checkbox" data-igtoggle="set" data-key="' + esc(x.key) + '"' + (x.on ? ' checked' : '') + '><span></span></span></label>';
        }
        return '<button class="row no-tile set" data-action="ig-set" data-key="' + esc(x.key) + '"><span class="body"><div class="label">' + esc(x.label) + '</div>' +
          '<div class="sub"><b>' + esc(x.value) + '</b>' + (changed ? ' · ' + changed : '') + '</div></span>' + chev() + '</button>';
      }).join('') + '</div></div>').join('');
    }
    function settingsTitle(d) {
      return 'Instagram boti · ' + d.total + ' ta sozlama' + (d.changed ? ' · ' + d.changed + ' tasi o\'zgartirilgan' : '');
    }
    function drawSettings(d) {  // saqlangandan keyin: ro'yxat javobdagi yangi qiymatlar bilan, sahifa joyidan siljimaydi
      cache.settings = d;
      const box = document.getElementById('ig-set');
      const sub = document.getElementById('ig-set-sub');
      if (box) box.innerHTML = settingsHtml(d);
      if (sub) sub.textContent = settingsTitle(d);
    }
    async function renderSettings(live) {
      $screen.innerHTML = up + title('Sozlamalar') + skeleton(8);
      let d;
      try { d = await api('api/ig/settings'); } catch (e) { if (live()) $screen.innerHTML = up + title('Sozlamalar') + failed(e); return; }
      if (!live()) return;
      cache.settings = d;
      $screen.innerHTML = up + '<div class="title">Sozlamalar<small id="ig-set-sub">' + esc(settingsTitle(d)) + '</small></div>' +
        '<div id="ig-set">' + settingsHtml(d) + '</div>' +
        '<p class="note">O\'zgarish darhol kuchga kiradi va Instagram boti qayta ishga tushganda ham saqlanadi. Qiymatni Instagram botining o\'zi tekshiradi; «standartga qaytarish» — .env dagi qiymat.</p>';
    }

    async function renderLogs(live) {
      $screen.innerHTML = up + title('Loglar') + skeleton(6);
      let d;
      try { d = await api('api/ig/logs'); } catch (e) { if (live()) $screen.innerHTML = up + title('Loglar') + failed(e); return; }
      if (!live()) return;
      cache.logs = d.items;
      const counts = d.items.length ? d.errors + ' ta xato, ' + d.warnings + ' ta ogohlantirish · yangisi tepada' : 'Instagram boti';
      $screen.innerHTML = up + '<div class="title">Loglar<small>' + counts + '</small></div>' +
        '<div class="tools"><button class="btn ghost small" data-action="ig-logs-refresh">' + icon('refresh') + 'Yangilash</button></div>' +
        '<div class="group logs">' + (d.items.length ? d.items.map((x, i) =>
          '<button class="logrow ' + esc(x.level) + '" data-action="ig-log" data-i="' + i + '"><span class="lt">' + esc(x.time.slice(0, 5) || '—') + '</span>' +
          '<span class="lb"><span class="ln">' + esc([x.name, x.day].filter(Boolean).join(' · ')) + '</span><span class="lm">' + esc(x.text) + '</span></span></button>').join('')
          : emptyState('check', 'Ogohlantirish yo\'q', 'Instagram boti oxirgi paytda xato yoki ogohlantirish yozmagan.')) + '</div>' +
        '<p class="note">Instagram boti faqat ogohlantirish va xatolarni saqlaydi (so\'nggi 60 ta); token va kalitlar yashirilgan.</p>';
    }

    function suggestionsHtml(items) {
      if (!items.length) return '<div class="group">' + emptyState('check', 'Yangi taklif yo\'q', 'Bot suhbatlardan, operator javoblaridan va maslahatchidan yangi ma\'lumot topsa, shu yerda taklif qiladi.') + '</div>';
      return (items.length > 1 ? '<div class="tools"><button class="btn small" data-action="ig-sug-all" data-do="apply">' + icon('check') + 'Hammasini qo\'shish</button>' +
        '<button class="btn ghost small" data-action="ig-sug-all" data-do="reject">Hammasini rad etish</button></div>' : '') +
        items.map((x) => '<div class="group ig-q"><div class="ig-q-head"><b>' + esc(x.section || (x.kind === 'style' ? 'Uslub' : 'Yangi ma\'lumot')) + '</b>' +
          (x.source ? '<span class="badge">' + esc(x.source) + '</span>' : '') + '</div>' +
          '<div class="ig-q-text">' + esc(x.text) + '</div>' + (x.why ? '<div class="ig-q-ctx">' + esc(x.why) + '</div>' : '') +
          '<div class="btn-row"><button class="btn" data-action="ig-sug" data-do="apply" data-id="' + x.id + '">' + icon('check') + 'Bazaga qo\'shish</button>' +
          '<button class="btn danger" data-action="ig-sug" data-do="reject" data-id="' + x.id + '" style="flex:0 0 52px" aria-label="Rad etish">' + icon('x') + '</button></div></div>').join('');
    }
    async function renderSuggestions(live) {
      $screen.innerHTML = up + title('Takliflar') + skeleton(4);
      let d;
      try { d = await api('api/ig/suggestions'); } catch (e) { if (live()) $screen.innerHTML = up + title('Takliflar') + failed(e); return; }
      if (!live()) return;
      cache.suggestions = d.items;
      $screen.innerHTML = up + '<div class="title">Takliflar<small>bilimlar bazasiga qo\'shish uchun · <span id="ig-sug-count">' + d.items.length + '</span> ta</small></div>' +
        '<div id="ig-sug">' + suggestionsHtml(d.items) + '</div>' +
        '<p class="note">Qo\'shilgan taklif bilimlar bazasining tegishli bo\'limiga yoziladi va bot darhol shunga tayanib javob beradi. Adashib qo\'shsangiz — O\'qitish → «Oxirgi o\'zgarishni qaytarish».</p>';
    }

    async function renderKnowledge(live) {
      $screen.innerHTML = up + title('Bilimlar bazasi') + skeleton(6);
      let d;
      try { d = await api('api/ig/knowledge'); } catch (e) { if (live()) $screen.innerHTML = up + title('Bilimlar bazasi') + failed(e); return; }
      if (!live()) return;
      const size = d.size < 1000 ? d.size + ' belgi' : (d.size < 10000 ? (d.size / 1000).toFixed(1).replace('.0', '') : Math.round(d.size / 1000)) + ' ming belgi';
      let html = up + '<div class="title">Bilimlar bazasi<small>' + size + ' · bot shu matn asosida javob beradi</small></div>';
      if (d.placeholders.length) {
        html += '<div class="section" style="margin-top:0"><div class="section-h">⚠️ To\'ldirilmagan joylar · ' + d.placeholders.length + '</div><div class="group">' +
          d.placeholders.map((x) => '<div class="hist"><span>' + esc(String(x).replace(/^[-•*]\s*/, '')) + '</span><span></span></div>').join('') + '</div>' +
          '<p class="note">Bu joylar bo\'sh ekan, bot shu savollarda sizdan so\'raydi.</p>' +
          '<div class="btn-row"><button class="btn" data-action="ig-fill-go">🧩 Bo\'sh joylarni to\'ldirish</button></div></div>';
      }
      html += '<div class="group" style="margin-top:12px"><div class="pre-text">' + esc(d.content) + '</div></div>' +
        (d.cut ? '<p class="note">Matn uzun — boshi ko\'rsatildi.</p>' : '') +
        '<p class="note">O\'zgartirish — O\'qitish suhbatida: nimani qo\'shish yoki tuzatish kerakligini oddiy so\'z bilan yozing.</p>' +
        '<div class="btn-row"><button class="btn secondary" data-action="ig-swap" data-to="teach">' + icon('chat') + 'O\'qitish suhbati</button></div>';
      $screen.innerHTML = html;
    }

    async function renderCoach(live) {
      $screen.innerHTML = up + title('Maslahatchi') + skeleton(4);
      let d;
      try { d = await api('api/ig/coach'); } catch (e) { if (live()) $screen.innerHTML = up + title('Maslahatchi') + failed(e); return; }
      if (!live()) return;
      let html = up + '<div class="title">Maslahatchi<small>suhbatlar va lidlar bo\'yicha AI maslahati</small></div>' +
        (d.busy ? callout(false, 'Maslahat tayyorlanmoqda — natija chatga keladi va shu ro\'yxatda paydo bo\'ladi.')
          : '<div class="btn-row" style="margin-top:0"><button class="btn" data-action="ig-coach-run">' + icon('sparkles') + 'Yangi maslahat olish</button></div>');
      html += d.items.length ? d.items.map((x, i) => '<details class="group ig-q"' + (i ? '' : ' open') + '><summary><b>' + esc(x.time) + '</b> · ' +
        esc(COACH_KINDS[x.kind] || x.kind) + (x.days ? ' · ' + x.days + ' kun' : '') + '</summary><div class="pre-text" style="padding:10px 0 0">' + esc(x.text) + '</div></details>').join('')
        : '<div class="group" style="margin-top:12px">' + emptyState('sparkles', 'Hali maslahat yo\'q', 'Maslahatchi suhbatlar, lidlar va reklamani ko\'rib, nimani yaxshilashni yozadi.') + '</div>';
      $screen.innerHTML = html;
    }

    function daysSheet(heading, note, action) {
      openSheet('<h3 class="sheet-title">' + esc(heading) + '</h3><p class="sheet-sub">' + esc(note) + '</p><div class="group">' +
        DAYS.map((n) => '<button class="row no-tile" data-action="' + action + '" data-days="' + n + '"><span class="body"><div class="label">So\'nggi ' + n + ' kun</div></span>' + chev() + '</button>').join('') + '</div>');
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
      // ---- v1.25
      'ig-sub': (el) => { cache.viaBot = true; location.hash = '#ig-bot/' + el.dataset.to; },  // hub → ichki ekran
      'ig-swap': (el) => { location.replace('#ig-bot/' + el.dataset.to); },  // ichki ekrandan ichki ekranga: «orqaga» baribir hub
      // «‹ Bot»: hub'dan kirilgan bo'lsa tarixda ortga, havola bilan ochilgan bo'lsa — hub'ning o'ziga
      'ig-up': () => { if (cache.viaBot) { cache.viaBot = false; history.back(); } else location.replace('#ig-bot'); },
      'ig-sheet-close': () => closeSheet(),
      'ig-state': () => textSheet('Bot holati', 'AI ulanishi, navbat va bugungi javoblar',  // matn — ochiq turgan ekran ma'lumotidan
        (state.route === 'ig-bot' ? (cache.bot || {}).state : ((cache.overview || {}).queue || {}).text) || 'Instagram boti holat matnini bermadi — uni yangilang.'),
      'ig-queue': (el) => guard(async () => { await post('api/ig/queue/resume', { answer: el.dataset.answer === '1' }); closeSheet(); rerender(); }),
      'ig-skip-ask': (el) => confirmSheet('Kutayotganlar o\'tkazib yuborilsinmi?', el.dataset.count + ' ta mijoz pauza paytida yozgan. O\'tkazib yuborilsa, bot ularga javob yozmaydi (suhbatlar «Suhbatlar»da qoladi).',
        'O\'tkazib yuborish', 'ig-queue', 'data-answer="0"', true),
      'ig-budget-ask': () => confirmSheet('Bugungi limit olib tashlansinmi?', 'Bot bugun kun oxirigacha cheklovsiz javob beradi — Claude xarajati odatdagidan ko\'p bo\'lishi mumkin. Ertaga limit yana ishlaydi.',
        'Limitni olib tashlash', 'ig-budget'),
      'ig-budget': () => guard(async () => { await post('api/ig/queue/budget_off', {}); closeSheet(); rerender(); }),
      'ig-block-ask': (el) => confirmSheet('Mijoz bloklansinmi?', 'Bot bu mijozning xabarlariga javob bermaydi. Istalgan payt blokdan chiqarasiz.',
        'Bloklash', 'ig-block', 'data-id="' + esc(el.dataset.id) + '" data-blocked="1"', true),
      'ig-block': (el) => guard(async () => {
        await post('api/ig/chats/' + encodeURIComponent(el.dataset.id) + '/block', { blocked: el.dataset.blocked === '1' });
        closeSheet();
        rerender();
      }),
      // sinov suhbati
      'ig-test-new': () => guard(async () => { await post('api/ig/test/start', {}); rerender(); }),
      'ig-test-fix': () => openSheet('<h3 class="sheet-title">Javobni tuzatish</h3><p class="sheet-sub">To\'g\'ri javob qanday bo\'lishi kerakligini yozing — bilimlar bazasi yangilanadi va bot shu savolga qayta javob beradi.</p>' +
        '<form data-form="ig-test-fix"><div class="field"><label>To\'g\'ri javob yoki ko\'rsatma</label><textarea name="text" maxlength="4000" required placeholder="Masalan: Kurs bepul ekanini ayt va telefon so\'ra"></textarea></div>' +
        '<div class="btn-row"><button class="btn" type="submit">' + icon('check') + 'Tuzatish</button></div></form>', (el) => el.querySelector('textarea').focus()),
      'ig-tests-ask': () => confirmSheet('Sinov savollari', 'Bot bilimlar bazasidagi «Sinov savollari» bo\'limidagi (bo\'lmasa — standart) 10 tagacha savolga javob beradi. Natija chatga keladi (1–3 daqiqa).',
        'Boshlash', 'ig-tests'),
      'ig-tests': () => guard(async () => { await post('api/ig/tests', {}); closeSheet(); }),
      'ig-report': () => openSheet('<h3 class="sheet-title">Hisobot</h3><p class="sheet-sub">Instagram: suhbatlar, lidlar, bot va operator javoblari</p><div class="group">' +
        PERIODS.map((x) => '<button class="row no-tile" data-action="ig-report-go" data-hours="' + x[0] + '"><span class="body"><div class="label">' + x[1] + '</div></span>' + chev() + '</button>').join('') + '</div>'),
      'ig-report-go': (el) => {
        const hours = Number(el.dataset.hours);
        const label = (PERIODS.find((x) => x[0] === hours) || [0, ''])[1];
        ask('report', 'Hisobot', label, label, () => api('api/ig/report', { method: 'POST', body: { hours } }), (r) => r.text);
      },
      'ig-analyze': () => daysSheet('AI tahlil', 'Mijozlar nimani ko\'p so\'rayapti va bilimlar bazasida nima yetishmaydi. Natija chatga keladi (1–3 daqiqa).', 'ig-analyze-go'),
      'ig-analyze-go': (el) => guard(async () => { await post('api/ig/analyze', { days: Number(el.dataset.days) }); closeSheet(); rerender(); }),
      'ig-coach-run': () => daysSheet('Yangi maslahat', 'Maslahatchi suhbatlar, lidlar va reklamani ko\'rib chiqadi. Natija chatga keladi (1–3 daqiqa).', 'ig-coach-go'),
      'ig-coach-go': (el) => guard(async () => { await post('api/ig/coach/run', { days: Number(el.dataset.days) }); closeSheet(); rerender(); }),
      'ig-diag': () => ask('diag', 'Tekshiruv', 'Ulanishlar tekshirilmoqda — 10–30 soniya…', 'Instagram botining holati',
        () => api('api/ig/diagnostics', { method: 'POST', body: {} }), (r) => r.text),
      'ig-fill': () => teachSend(null),
      'ig-fill-go': () => { cache.fillOnOpen = true; location.replace('#ig-bot/teach'); },
      'ig-undo-ask': () => confirmSheet('Oxirgi o\'zgarish qaytarilsinmi?', 'Bilimlar bazasi oxirgi o\'zgarishdan oldingi holatiga qaytadi (o\'qitish suhbati, taklif yoki savolga javob orqali kiritilgan o\'zgarish).',
        'Qaytarish', 'ig-undo'),
      'ig-undo': () => guard(async () => { await post('api/ig/teach/undo', {}); closeSheet(); }),
      'ig-clear-ask': () => confirmSheet('Suhbat tozalansinmi?', 'Faqat o\'qitish suhbatining yozishmasi o\'chadi. Bilimlar bazasi o\'zgarmaydi.', 'Tozalash', 'ig-teach-clear'),
      'ig-teach-clear': () => guard(async () => { await post('api/ig/teach/clear', {}); closeSheet(); rerender(); }),
      'ig-sug-all': (el) => {
        const n = (cache.suggestions || []).length;
        if (!n) return;
        if (el.dataset.do === 'reject') confirmSheet('Hamma taklif rad etilsinmi?', n + ' ta taklif ro\'yxatdan olib tashlanadi, bilimlar bazasi o\'zgarmaydi.', 'Hammasini rad etish', 'ig-sug', 'data-do="reject" data-id="all"', true);
        else confirmSheet('Hamma taklif qo\'shilsinmi?', n + ' ta taklif bilimlar bazasiga yoziladi va bot darhol shunga tayanib javob beradi.', 'Hammasini qo\'shish', 'ig-sug', 'data-do="apply" data-id="all"');
      },
      'ig-sug': (el) => guard(async () => {
        const ids = el.dataset.id === 'all' ? (cache.suggestions || []).map((x) => x.id) : [Number(el.dataset.id)];
        if (!ids.length) return;
        const r = await post('api/ig/suggestions/' + (el.dataset.do === 'reject' ? 'reject' : 'apply'), { ids });
        closeSheet();
        cache.suggestions = r.items;
        const box = document.getElementById('ig-sug');
        if (box) box.innerHTML = suggestionsHtml(r.items); else rerender();
        const count = document.getElementById('ig-sug-count');
        if (count) count.textContent = r.items.length;
      }),
      // sozlamalar
      'ig-set': (el) => {
        const x = [].concat(...((cache.settings || {}).groups || []).map((g) => g.items)).find((i) => i.key === el.dataset.key);
        if (!x) return;
        const numeric = x.kind === 'int' || x.kind === 'float';
        openSheet('<h3 class="sheet-title">' + esc(x.label) + '</h3><p class="sheet-sub">Standart qiymat: ' + esc(x.default || '—') + (x.changed ? ' · hozir o\'zgartirilgan' : '') + '</p>' +
          '<form data-form="ig-set"><input type="hidden" name="key" value="' + esc(x.key) + '"><div class="field"><label>Qiymat</label>' +
          '<input name="value" value="' + esc(x.edit) + '" maxlength="200" autocomplete="off" autocapitalize="off" spellcheck="false"' + (numeric ? ' inputmode="decimal"' : '') +
          (x.kind === 'hours' ? ' placeholder="09:00-18:00"' : x.kind === 'model' ? ' placeholder="claude-…"' : x.kind === 'chat' ? ' placeholder="-100… yoki @kanal"' : '') + '></div>' +
          '<div class="btn-row"><button class="btn" type="submit">Saqlash</button></div>' +
          (x.changed ? '<div class="btn-row"><button class="btn ghost" type="button" data-action="ig-set-reset" data-key="' + esc(x.key) + '">Standart qiymatga qaytarish</button></div>' : '') + '</form>' +
          (x.kind === 'model' ? '<p class="note">Yangi modelni Instagram boti avval sinab ko\'radi — bir necha soniya.</p>' : ''),
        (sheet) => { const input = sheet.querySelector('input[name=value]'); input.focus(); input.select(); });
      },
      'ig-set-reset': (el) => slow('set', async () => { const r = await post('api/ig/settings', { key: el.dataset.key, reset: true }); closeSheet(); drawSettings(r); }),
      // loglar, zaxira, Excel
      'ig-logs-refresh': () => rerender(),
      'ig-log': (el) => {
        const x = (cache.logs || [])[Number(el.dataset.i)];
        if (!x) return;
        openSheet('<h3 class="sheet-title">' + esc(x.level === 'error' ? 'Xato' : x.level === 'warning' ? 'Ogohlantirish' : 'Yozuv') + '</h3><p class="sheet-sub">' +
          esc([x.day, x.time, x.name].filter(Boolean).join(' · ')) + '</p><div class="group"><div class="pre-text mono">' + esc(x.text) + '</div></div>');
      },
      'ig-backup': () => guard(async () => { toast('Zaxira olinmoqda…'); await post('api/ig/backup', {}); }),
      'ig-excel': () => openSheet('<h3 class="sheet-title">Lidlar — Excel</h3><p class="sheet-sub">Fayl shu botning chatiga keladi</p><div class="group">' +
        EXCEL_DAYS.map((x) => '<button class="row no-tile" data-action="ig-excel-go" data-days="' + x[0] + '"><span class="body"><div class="label">' + x[1] + '</div></span>' + chev() + '</button>').join('') + '</div>'),
      'ig-excel-go': (el) => guard(async () => { toast('Fayl tayyorlanmoqda…'); await post('api/ig/leads/excel', { days: Number(el.dataset.days) }); closeSheet(); }),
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
      // ---- v1.25
      'ig-teach': (fd) => { const text = String(fd.get('text') || '').trim(); if (text) teachSend(text); },
      'ig-test': (fd) => {
        const text = String(fd.get('text') || '').trim();
        const box = document.getElementById('ig-test');
        const form = document.querySelector('form[data-form="ig-test"]');
        if (!text || !box || !form) return;
        if (pending.has('test')) { toast('Bot hali javob yozmoqda — biroz kuting'); return; }
        const button = form.querySelector('button');
        const before = box.innerHTML;
        slow('test', async () => {
          if (!box.querySelector('.msg')) box.innerHTML = '';
          box.querySelectorAll('.fix, #ig-test-note').forEach((x) => x.remove());  // tuzatish — faqat oxirgi javob uchun
          box.insertAdjacentHTML('beforeend', bubble({ mine: true, text }) + '<div class="msg assistant typing" id="ig-typing">Bot yozmoqda…</div>');
          box.lastElementChild.scrollIntoView({ block: 'end' });
          form.reset();
          button.disabled = true;
          try {
            const r = await api('api/ig/test', { method: 'POST', body: { text } });
            const typing = document.getElementById('ig-typing');
            if (typing) {
              typing.outerHTML = botBubble(r.reply, r.actions) + FIX_LINK;
              box.lastElementChild.scrollIntoView({ block: 'end' });
              const tools = document.querySelector('#screen .tools');  // birinchi xabardan keyin — «Yangidan boshlash»
              if (tools && !tools.querySelector('[data-action=ig-test-new]')) tools.insertAdjacentHTML('afterbegin', TEST_NEW);
            }
          } catch (e) {
            if (box.isConnected) { box.innerHTML = before; form.elements.text.value = text; }
            throw e;
          } finally {
            button.disabled = false;
          }
        });
      },
      'ig-test-fix': (fd) => {
        const text = String(fd.get('text') || '').trim();
        if (!text) return;
        slow('test', async () => {
          const sheet = waitSheet('Javobni tuzatish', 'Bilimlar bazasi yangilanmoqda, bot qayta javob bermoqda…');
          try {
            const r = await api('api/ig/test/fix', { method: 'POST', body: { text } });
            notify('success');
            cache.testNote = r.note || 'Bilimlar bazasi yangilandi.';
          } finally {
            if (sheet.isConnected) closeSheet();
          }
          if (state.route === 'ig-bot' && state.param === 'test') rerender();  // tarixda — yangi javob
        });
      },
      'ig-set': (fd) => {
        const button = document.querySelector('form[data-form="ig-set"] button[type=submit]');
        if (pending.has('set')) return;
        if (button) button.disabled = true;
        slow('set', async () => {
          const r = await post('api/ig/settings', { key: String(fd.get('key')), value: String(fd.get('value') || '').trim() });
          closeSheet();
          drawSettings(r);
        }).then(() => { if (button) button.disabled = false; });
      },
    };
    function change(t) {
      if (t.dataset.igtoggle === 'set') {  // sozlama tumbleri (ha / yo'q)
        slow('set', async () => drawSettings(await post('api/ig/settings', { key: t.dataset.key, value: t.checked })))
          .then((ok) => { if (!ok) t.checked = !t.checked; });
        return;
      }
      if (t.dataset.igtoggle !== 'pause') return;
      const paused = !t.checked;
      guard(async () => {
        const r = await api('api/ig/pause', { method: 'POST', body: { paused } });
        notify(paused ? 'warning' : 'success');
        toast(r.message + (r.waiting ? ' · ' + r.waiting + ' ta mijoz kutyapti' : ''));
        rerender();
      }).then((ok) => { if (!ok) t.checked = !t.checked; });
    }

    const outside = (fn) => (live) => { cache.viaBot = false; return fn(live); };  // «Bot»dan tashqari ekran
    return {
      tabs: TABS, actions, forms, change,
      render: { 'ig-home': outside(renderHome), 'ig-chats': outside(renderChats), 'ig-ask': outside(renderAsk),
                'ig-leads': outside(renderLeads), 'ig-bot': renderBot },
    };
  };
})();
