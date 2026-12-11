# Claude Telegram bot (shaxsiy yordamchi)

Claude API asosida ishlaydigan shaxsiy Telegram bot. Max tarifidagi oylik $100 API kredit bilan ishlaydi.

## Imkoniyatlar

- **Zaxira AI (🔑 /ai_kalit, v1.22):** Claude kreditida pul tugasa, kalit bekor qilinsa yoki Anthropic serverlari band bo'lsa — bot o'zi zaxira kalitga o'tadi (boshqa akkauntdagi Claude kaliti, OpenAI yoki Google Gemini) va ishlayveradi: internet qidiruvi, PDF va rasm o'qish, fayl yaratish, hisobot vositalari bilan. Asosiy kalit tuzalgach o'zi qaytadi va sizga xabar beradi. Kalitni chatga yuborasiz (xabar darhol o'chiriladi) yoki Mini App → Admin → AI kalitlari. Batafsil — pastda «Zaxira AI»
- **Server boshqaruvi va sozlamalar (🖥 /server, ⚙️ /sozlama, v1.23):** serverga kirmasdan — Mini App → Admin → **Server**: versiya, ishlash vaqti, baza va disk hajmi, GitHub'dan yangilash va oldingi versiyaga qaytish (shu ilovaning o'zida tasdiqlanadi), baza zaxirasi, loglar (kalit va tokenlar yopilgan), qayta ishga tushirish. **Sozlamalar**: serverdagi `.env` qiymatlari — modellar, kredit, qidiruv, zaxira vaqti, Meta Ads va Instagram ulanishi — ilovadan yoki chatdagi `/sozlama` bilan; qiymat saqlashdan oldin tekshiriladi, maxfiy qiymatlar ko'rsatilmaydi (faqat almashtiriladi). Batafsil — pastda «Server boshqaruvi va sozlamalar»
- **Hisobotlar ilovada (v1.24):** Mini App → Hisobotlar → **Lidlar** — har kunning lidlari (natija bo'yicha filtr, ism yoki telefon bo'yicha qidiruv), lid kartasi (telefonni bosib qo'ng'iroq, belgilar tarixi, guruhdagi post) va natijani ilovadan belgilash; **Qayta qo'ng'iroq** navbati; **Yana** — Operatorlar, Vaucherlar, Reklama (sarf, lid narxi, kimga arzon), bir bosishda Kundalik, AI tavsiya va ixtiyoriy davr Excel. Batafsil — pastda «Hisobotlar ilovada»
- **Mini App (📱 /ilova):** Telegram ichidagi ilova — sozlamalar (model, fikrlash, qidiruv, rejim), suhbatlar tarixi va qidiruv, yaratilgan fayllar galereyasi, xarajat grafiklari, egasi uchun admin panel; Telegram mavzusiga mos yorug'/qorong'i ko'rinish. Chatning menyu tugmasidan yoki /ilova bilan ochiladi (sozlash: pastda «Mini App»)
- **Call center hisobotlari (📊 /hisobot):** bot lidlar guruhida operatorlarning reaksiya va izohlarini o'qiydi (izohni AI tahlil qiladi) va har kuni 19:00 da rahbarlar guruhiga jadval yuboradi: kim nechta lidga qo'ng'iroq qildi, nechtasi keladi / ko'tarmadi / kelmaydi, kurslar va rad sabablari. Hech kim belgilamagan lid haqida operatorlarga eslatadi. Sozlash — Mini App → Hisobotlar (pastda «Call center hisobotlari»)
- **Vazifalar (📋 /vazifa):** «#vazifa @username nima qilish kerak, qachongacha» — guruhda yoki botga lichkada. Bot ✍️ qo'yadi, muddatida «📋 Vazifalar» guruhida ijrochini belgilab «Bajardingizmi?» deb so'raydi (Ha / Yo'q), javob bo'lmasa qayta so'raydi va sizga xabar beradi. Takroriy vazifalar («har dushanba») ham bor; ro'yxat — /vazifalar va Mini App
- **Kundalik va Excel (📓 /kundalik, 📊 /excel):** har ish kuni 20:00 da sizga lichkada kundalik (call center raqamlari va vazifalar); har dushanba va oyning 1-sanasi haftalik / oylik Excel hisobot — rahbarlar guruhiga telefon raqamlari yashirilgan nusxa, sizga to'liq nusxa. Hammasi Mini App → Hisobotlar → «Arxiv»da
- **Xodimlar ismi bilan (🧑‍💼 /xodimlar, v1.11–1.12):** operator, administrator, rahbar va boshqa bo'limlarni (Marketing, Menejer…) bitta xabar bilan qo'shasiz (`@username — Ism — rol`) — hisobotlarda Telegram nomi emas, siz yozgan ism chiqadi: administrator jadvalda operatorlar bilan, lidni o'zi belgilagan rahbar va bo'lim xodimlari — alohida qatorlarda. Bir odamning ikki akkaunti (shaxsiy va ish) — bitta odam
- **Hisobot rasmi (v1.12):** kunlik hisobot jadvali chiroyli rasm bo'lib keladi (to'liq ismlar, rangli status ustunlari, natija chizig'i, JAMI), ostida qisqa matn — yangi lidlar, kurslar, izohlardan. Rasmni bot o'zi kod bilan chizadi (raqamlar aniq); o'chirish — Mini App → Hisobotlar → Yana → Sozlamalar → «Rasm ko'rinishida»
- **AI'dan hisobot so'rash (v1.10, v1.13):** chatda oddiy yozing — «bugun nechta qo'ng'iroq bo'ldi?», «5-noyabrda nechta lid tushdi?», «o'tgan hafta Excel'ini tashla», «qaysi kursdan lid ko'p?», «rahbarlar guruhida bugun nima deyishdi?», «bu oy qancha xarajat bo'ldi?» — bot hisobot, guruh yozishmalari va o'z holatini o'qib javob beradi, kunlik hisobot yoki Excel'ni shu chatga yuboradi. Rahbarlar ham botga yozib so'raydi (telefon raqamlari yashirilgan). Batafsil — pastda «AI'dan hisobot so'rash»
- **Kunlik tavsiya (💡 /tavsiya, v1.15):** har ish kuni 20:30 da eng kuchli model (Fable 5.2) kun natijalari, lidlar, operator izohlari, guruh yozishmalari, vaucher va vazifalarni ko'rib chiqib, sizga lichkada nimani yaxshilash kerakligini yozadi: reklama (qaysi kurs, hudud, yosh, soatni kuchaytirish, qaysi mavzuda reklama berish), call center (operatorlar ismi bilan), vaucher, vazifalar; operatorlarga uzatish uchun tayyor xabar — alohida. Batafsil — pastda «Kunlik tavsiya»
- **Reklama nazorati (📣 /reklama, v1.16):** ish vaqtida odatdagidan uzoq lid tushmasa — sizga darrov xabar (reklama, forma yoki forma → Telegram ulanishini tekshirish uchun); Meta Ads ulansa — kunlik sarf, Meta lidlari, guruhga tushganlar, «keladi» va vaucher narxi, kampaniyalar, rad etilgan reklama va kabinet muammolari haqida ogohlantirish; kundalik va kunlik tavsiyada reklama tahlili; v1.20 dan kesimlar — qaysi yosh, jins, hudud, platforma, joylashuv (Reels, Stories) va soatda lid arzon (`/reklama kesim`). Faqat sizga ko'rinadi. Batafsil — pastda «Reklama nazorati»
- **Qayta qo'ng'iroq va lid → vaucher (🔁 /qayta, v1.17):** operator «ertaga 15:00 da qilaman» deb yozsa yoki 🆒 / 🤔 qo'ysa, lid navbatga tushadi va vaqti kelganda bot o'sha operatorga lichkada eslatadi; kunlik hisobotda «🔁 Qayta qo'ng'iroq: 9/12 bajarildi», kundalikda — kim qilmagani. Vaucherga yuborilgan odam lidlar guruhidagi lidi bilan F.I.Sh. bo'yicha bog'lanadi: qaysi lid vaucherga yetdi va lidga kim qo'ng'iroq qilgan edi (/vaucher, AI, Excel «Vaucher» ustuni)
- **Instagram (📷 /instagram, v1.21):** alohida ishlaydigan Instagram DM botining ma'lumoti TTA Yordamchi ichida — avto-javob holati, suhbatlar, bot bilmagan savollar, javob kutayotgan mijozlar, Instagram lidlari; Mini App'dan savolga javob, mijozga yozish, lid holati, avto-javobni to'xtatish; kundalik va kunlik tavsiyada Instagram bloki. **v1.25 — Instagram botini ilovadan boshqarish:** Mini App → Instagram → **Bot** — o'qitish suhbati, sinov suhbati (javobni tuzatish), takliflar, bilimlar bazasi, hisobot, AI tahlil, maslahatchi, Instagram botining sozlamalari, tekshiruv, loglar, zaxira nusxa; javob navbati, mijozni bloklash, lidlar Excel fayli. Faqat sizga. Batafsil — pastda «Instagram»
- **Ish qoidalari — «eslab qol» (📌 /qoidalar, v1.19):** botga «eslab qol: …» yoki «yodda tut: …» deb yozasiz — qoida saqlanadi va botdagi hamma AI'ga (suhbat, rahbar savollari, vaucher o'qish, kunlik tavsiya, izohlar tahlili, tarjima) yetib boradi: ish tartibini kodni o'zgartirmasdan o'rgatasiz. Qo'shish faqat sizga; ro'yxat va o'chirish — /qoidalar yoki Mini App → Admin panel
- **sertifikat.mehnat.uz bilan solishtirish (🔎 /solishtir, v1.18):** tizimdan yuklangan Excel'ni (yoki ro'yxat rasmini) botga tashlaysiz — bot har odamni vaucher guruhi va lidlar bilan JSHSHIR / F.I.Sh. bo'yicha solishtiradi: kim biziki, kim yubordi, lidga kim qo'ng'iroq qilgan, tizimdagi holati; holatlar bazada yangilanadi, natija — Excel
- **Vaucherlar (📄 /vaucher, v1.14):** botni vaucher guruhiga qo'shasiz — xodimlar kimni vaucherga yuborganini yozadi va rasm tashlaydi, AI har xabar va rasmni o'qib ro'yxat qiladi (F.I.Sh., telefon, kurs, tuman, mahalla, JSHSHIR / pasport, holati); kunlik hisobotda «📄 Vaucher: N ta», kim nechta yubordi. Eski xabarlar — Telegram Desktop eksporti (ZIP). Batafsil — pastda «Vaucherlar»
- **Fayl yaratish:** «Word qilib ber», «Excel jadval tuz», «taqdimot tayyorla», «PDF qil» — bot Word (.docx), Excel (.xlsx), PowerPoint (.pptx), PDF, CSV, Markdown yoki matn faylni o'zi yasab chatga yuboradi; raqamli ma'lumot bo'yicha grafik (ustunli, chiziqli, doira) chizadi
- **Fayllar ustida amallar:** skaner rasmi yoki PDF → Word (matn ko'chiriladi); Word faylni formatini saqlab tarjima qilish; PDF'larni birlashtirish, sahifalarini olish/bo'lish/burish, rasmlarni PDF qilish; ikki hujjatni solishtirish — oddiy so'z bilan so'raladi
- **Modellar:** Fable 5.2, Fable 5.1, Opus 5.5, Sonnet 5.5, Haiku 5.5 — `/model` bilan almashtiriladi; **✨ Avto** savol murakkabligiga qarab arzon yoki kuchli modelni o'zi tanlaydi
- **Ish rejimlari:** `/rejim` — rasmiy xat (TKHTA nomidan), Instagram post, Meta reklama, tarjimon, dasturchi
- **Javob ostidagi tugmalar:** 🔄 qayta, ✂️ qisqartirish, 🌐 tarjima (uz/ru/en), 📄 Word fayl, 🔡 kirill yozuvi
- **Suhbatlar tarixi:** `/tarix` — eski suhbatlar ro'yxati va qidiruv, istalganiga qaytib davom ettirish
- **Shablonlar:** `/shablon` — tez-tez yuboriladigan so'rovlar bir tugmada
- **Havolalarni o'qish:** maqola yoki PDF havolasi yuborilsa, bot uni o'qib chiqadi (ichki tarmoq manzillari — localhost, 10.x, 192.168.x — o'qilmaydi)
- **Byudjet nazorati:** kredit 50/80/100% ga yetganda egasiga xabar; 90% dan keyin hamma tejamkor modelga o'tadi
- **Haftalik zaxira:** `data/bot.db` nusxasi har dushanba tunda (03:30) egasiga yuboriladi (`/zaxira` — hozir). Kun va vaqt — `.env` da `BACKUP_DAY` (dushanba … yakshanba yoki `har kuni`) va `BACKUP_TIME`; bot o'chiq turgan bo'lsa, ishga tushganda yuboriladi. Nusxaga suhbatlardagi PDF/rasm baytlari kirmaydi (Telegram 50 MB chegarasiga sig'sin); baribir katta bo'lsa `.zip` qilinadi yoki bot to'liq bazani serverdan olishni aytadi
- **Lotin ↔ kirill:** `/kirill`, `/lotin`
- **Fikrlash darajasi:** `/effort` (low … max)
- **Fayllar:** rasm, PDF, Word (.docx), Excel (.xlsx), matn/kod fayllari. Albom (bir nechta rasm) ham bo'ladi
- **Internet qidiruvi:** yangi ma'lumot kerak bo'lsa Claude o'zi qidiradi, manbalarni ko'rsatadi (`/qidiruv` bilan yoq/o'chir)
- **Xarajat hisoboti:** har javob ostida narx va bugungi sarf, `/xarajat` — kun/davr/model bo'yicha
- **Jonli javob:** javob yozilayotganini ko'rib turasiz, ⏹ tugmasi bilan to'xtatish mumkin
- **Suhbat xotirasi:** bot oldingi xabarlarni eslaydi, `/new` — yangi suhbat
- **Zaxira model:** Fable yoki Opus so'rovni rad etsa (kiberxavfsizlik, biologiya kabi mavzular), javobni avtomatik Opus 4.8 beradi
- **Chiroyli ko'rinish:** `/start` — rasmli bosh menyu va tez tugmalar (model, fikrlash, qidiruv, xarajat); bot profili (rasm, tavsif) yangilanishda avtomatik o'rnatiladi
- **Parol bilan himoya:** egasi (`OWNER_IDS`) har doim kiradi; boshqalar faqat siz o'rnatgan parolni yozib kiradi
- **Kompyutersiz yangilash:** yangi versiyani .zip qilib botga yuborasiz yoki `/yangilash github` deysiz — bot so'nggi versiyani GitHub'dan o'zi yuklab o'rnatadi, ishlamasa eski versiyani o'zi tiklaydi; yangi versiya chiqqanini har kuni tekshirib, bir marta xabar beradi

## Buyruqlar

| Buyruq | Vazifasi |
|---|---|
| `/new` | Yangi suhbat (kontekst tozalanadi — javoblar arzonlashadi) |
| `/model` | Modelni tanlash (✨ Avto, Fable, Opus, Sonnet, Haiku) |
| `/rejim` | Ish rejimi: rasmiy xat, Instagram post, Meta reklama, tarjimon, dasturchi |
| `/tarix` | Suhbatlar tarixi; `/tarix so'z` — qidiruv |
| `/shablon` | Shablonlar; `/shablon qo'sh Nomi` + keyingi qatorda matn |
| `/kirill`, `/lotin` | Yozuvni o'girish (matn yoki xabarga reply) |
| `/ilova` | Mini App: sozlamalar, tarix, fayllar, xarajat (egasi uchun admin panel ham) |
| `/effort` | Fikrlash darajasi |
| `/qidiruv` | Internet qidiruvini yoqish/o'chirish |
| `/xarajat` | Sarf hisoboti; har javob ostidagi narxni yoqish/o'chirish |
| `/yordam` | Yordam |

Faylni izohsiz yuborsangiz, bot uni keyingi savolingiz bilan birga ko'rib chiqadi. Yuborilgan fayllar 2 soat davomida fayl amallari (PDF, tarjima, solishtirish) uchun eslab turiladi.

**Fayl yaratish — misollar:**

- «Shu ma'lumotlar asosida Excel jadval tuz» · «Hisobotni Word qilib ber» · «5 slaydlik taqdimot tayyorla» · «PDF qilib yubor»
- «Oylar bo'yicha sotuv grafigini chiz» (Excel fayl yuborib)
- Skaner rasmini yuborib: «Word hujjat qilib ber»
- Word fayl yuborib: «rus tiliga tarjima qil, formatini saqla»
- Ikki PDF yuborib: «ikkalasini birlashtir» · «2–5 sahifalarini alohida PDF qil» · «har sahifani alohida fayl qil»
- Ikki hujjat yuborib: «farqlarini ko'rsat»

Bot fayl yaratganda javob ostida «📎 1» (yuborilgan fayllar soni) ko'rinadi. Word tarjimasi abzats uslubi, jadval va rasmlarni saqlaydi; abzats ichidagi aralash formatlash (bitta so'z qalin) birinchi so'z uslubiga tenglashadi.

**Faqat egasi uchun** (menyuda ham faqat sizga ko'rinadi):

| Buyruq | Vazifasi |
|---|---|
| `/parol YANGI_PAROL` | Kirish parolini o'rnatish yoki almashtirish (`/parol off` — o'chirish) |
| `/foydalanuvchilar` | Parol bilan kirganlar, ularni chiqarish yoki qaytarish |
| `/yangilash` | Botni yangilash: buyruqdan keyin .zip yuborasiz; `/yangilash github` — so'nggi versiyani GitHub'dan o'zi yuklaydi; `/yangilash tekshir` — yangi versiya bormi |
| `/versiya` | Joriy versiya va qaytish mumkin bo'lgan versiyalar |
| `/qaytarish` | Oldingi versiyaga qaytish |
| `/kod` | Botning joriy kodi (.zip) — yangi funksiya so'raganda Claude'ga yuborish uchun |
| `/zaxira` | Bazaning zaxira nusxasini hozir olish |
| `/server` (`/holat`) | Server holati: versiya, ishlash vaqti, baza va disk hajmi, zaxira, yangi versiya, kuchga kirmagan sozlamalar; tugmalar — qayta ishga tushirish, loglar, sozlamalar |
| `/loglar` (`/logs`) | Oxirgi ogohlantirish va xatolar; `/loglar hammasi` — hamma yozuvlar, `/loglar xato` — faqat xatolar, `/loglar fayl` — to'liq log fayl (kalit va tokenlar yopilgan) |
| `/qayta_ishga` (`/restart`) | Botni qayta ishga tushirish (tasdiq bilan, 10–30 soniya); tayyor bo'lgach bot o'zi yozadi |
| `/sozlama` (`/settings`) | Serverdagi `.env` sozlamalari: ro'yxat; `/sozlama MAX_TOKENS` — batafsil; `/sozlama MAX_TOKENS 64000` — o'zgartirish; `/sozlama MAX_TOKENS standart` — standartga qaytarish. Kalit yoki token yozilgan xabar darhol o'chiriladi |
| `/hisobot` (`/report`) | Call center hisoboti — hozirgi holat; «Rahbarlarga yuborish» tugmasi |
| `/guruhlar` (`/groups`) | Bot kuzatayotgan guruhlar va ularning turi (lidlar / rahbarlar / vazifalar) |
| `/vazifa` (`/task`) | Vazifa berish: `/vazifa @username nima qilish kerak, qachongacha` (yoki shunchaki `#vazifa …`) |
| `/vazifalar` (`/tasks`) | Ochiq vazifalar va ularning holati |
| `/kundalik` (`/journal`) | Bugungi kundalik — hozirgi holat (har ish kuni 20:00 da o'zi keladi) |
| `/excel` (`/export`) | Haftalik yoki oylik Excel hisobot: o'tgan / shu hafta, o'tgan / shu oy |
| `/xodimlar` (`/staff`) | Xodimlar ro'yxati; bitta xabarda qo'shish: har qatorga `@username — Ism — rol` (operator, admin, rahbar, istisno, o'chir). Username'i yo'q xodim — kontaktini botga ulashing |
| `/vaucher` (`/voucher`) | Vaucherga yuborilganlar: bugun, hafta, oy, kim nechta yubordi; keyin Telegram Desktop eksporti (ZIP) yuborilsa — eski xabarlar ham o'qiladi |
| `/tavsiya` (`/advice`) | Kunlik AI tavsiya: so'nggi tugagan hisobot kuni bo'yicha (har ish kuni 20:30 da o'zi keladi); `/tavsiya bugun` — hozirgi holat, `/tavsiya 21:00` — vaqti, `/tavsiya o'chir` / `yoq` |
| `/qoidalar` (`/rules`) | Ish qoidalari: ro'yxat va «🗑» bilan o'chirish (qo'shish — botga «eslab qol: …» deb yozing; faqat egasi) |
| `/solishtir` (`/compare`) | sertifikat.mehnat.uz ro'yxati bilan solishtirish: keyin Excel (yoki ro'yxat rasmi) yuboriladi — kim biziki, kim yubordi, tizimdagi holati; natija Excel'da (faqat egasi) |
| `/qayta` (`/callbacks`) | Qayta qo'ng'iroq navbati: vaqti o'tganlar (operator bo'yicha), bugungi va keyingi kunlarga rejalanganlar, so'nggi 7 kunda nechtasi bajarildi |
| `/reklama` (`/ads`) | Reklama nazorati: lid oqimi holati; Meta Ads ulangan bo'lsa — bugun, kecha, 7 va 30 kun sarf, lid / «keladi» / vaucher narxi, kampaniyalar, «Kimga arzon» (kesimlar), muammoli reklamalar. `/reklama kesim` — yosh, jins, hudud, platforma, joylashuv, qurilma va soat bo'yicha sarf va lid narxi (7 kun; `/reklama kesim 30` — 30 kun). `/reklama o'chir` / `yoq` — ogohlantirishlar |
| `/instagram` (`/ig`) | Instagram boti: avto-javob holati, so'nggi 24 soat (suhbatlar, lidlar, bot va operator javoblari), bot bilmagan savollar, javob kutayotgan mijozlar; «❓ Savollar», «⏳ Javobsizlar», «📋 Lidlar» tugmalari va Mini App'dagi Instagram bo'limi |

## Mini App (Telegram ichidagi ilova)

Ilova botning o'zida ishlaydi (alohida server kerak emas): konteyner ichida `WEBAPP_PORT` (8091) portida HTTP server turadi, docker-compose uni faqat `127.0.0.1` ga ochadi. Telegram ilovani faqat **HTTPS** manzildan ochadi, shuning uchun serverdagi Caddy (yoki Nginx) orqali tashqariga chiqariladi. Kirish: Telegram imzosi (initData) bot tokeni bilan tekshiriladi, ilovaga faqat egasi, parol bilan kirganlar va hisobotlar ro'yxatidagi rahbarlar kiradi.

**Tez yo'l (bitta buyruq, serverda):** `cd /root/claude-telegram-bot && bash install.sh miniapp` — Caddy'ga `/yordamchi` yo'lini qo'shadi, `.env` ga `WEBAPP_URL=https://bepulkurs.uz/yordamchi/` yozadi, konteynerni qayta yaratadi va tekshiradi. Boshqa manzil kerak bo'lsa: `bash install.sh miniapp https://DOMEN/yol/` (subdomen bo'lsa, avval DNS'da A yozuv). Qo'lda qilmoqchi bo'lsangiz — quyidagi 3 qadam.

**1. Manzil tanlang.** Eng oson yo'l — serverda allaqachon HTTPS bilan ishlayotgan domenga papka qo'shish, masalan `https://bepulkurs.uz/yordamchi/`. Caddyfile'ga (`/etc/caddy/Caddyfile`) shu domen blokiga qo'shing:

```
bepulkurs.uz {
    # ... mavjud sozlamalar o'z joyida qoladi ...
    redir /yordamchi /yordamchi/ 301
    handle_path /yordamchi/* {
        reverse_proxy 127.0.0.1:8091
    }
}
```

va `systemctl reload caddy`. Alohida subdomen istasangiz — DNS'da `A` yozuv (`yordamchi.bepulkurs.uz → server IP`) va Caddyfile'da:

```
yordamchi.bepulkurs.uz {
    reverse_proxy 127.0.0.1:8091
}
```

**2. `.env` ga yozing** (`/root/claude-telegram-bot/.env`):

```
WEBAPP_URL=https://bepulkurs.uz/yordamchi/
WEBAPP_PORT=8091
```

**3. Konteynerni qayta yarating** (port va `.env` o'zgargani uchun bir marta): `docker compose up -d --force-recreate`. Bot ishga tushganda chatning menyu tugmasini «Ilova» qilib qo'yadi; `/start` menyusida va `/ilova` da 📱 tugma chiqadi.

Tekshirish: serverda `curl -s http://127.0.0.1:8091/health` → `{"ok": true, ...}`; brauzerda `https://bepulkurs.uz/yordamchi/` sahifasi «Faqat Telegram ichida» deb ochilsa — hammasi joyida (ilovaning o'zi faqat Telegram'dan ishlaydi).

Ilova ikki bo'limdan iborat, ochilganda tanlanadi: **AI yordamchi** (egasi va parol bilan kirganlar) va **Hisobotlar** (egasi va «Kirish» ro'yxatidagi rahbarlar; quyida). Faqat bittasiga ruxsati borga tanlov chiqmaydi. Instagram boti ulangan bo'lsa, egasiga uchinchi bo'lim — **Instagram** ham chiqadi (pastda «Instagram»).

AI bo'limi nimalarni qiladi: model/fikrlash/qidiruv/rejimni almashtiradi, chatga savol yuboradi (javob chatda yoziladi), eski suhbatni davom ettiradi, bot yaratgan fayllarni qayta yuboradi yoki yuklab beradi (nusxalar `data/files/` da, har foydalanuvchi uchun `FILES_MAX_MB`), 30 kunlik sarf grafigi va modellar bo'yicha taqsimot; egasi uchun **Admin** — parol, foydalanuvchilar, ish qoidalari, AI kalitlari, **Server** (holat, yangilash va oldingi versiyaga qaytish — shu yerda tasdiqlanadi, zaxira, loglar, qayta ishga tushirish) va **Sozlamalar** (`.env` qiymatlari); batafsil — pastda «Server boshqaruvi va sozlamalar».

## Call center hisobotlari

Bot lidlar guruhidagi (kanalning izohlar guruhi) har bir lid postini, operatorlarning unga qo'ygan reaksiyasini va izohini yozib boradi. Lidlar guruhiga hech narsa yozmaydi — faqat o'qiydi (bot guruhga faqat «📋 Vazifalar» guruhida «Bajardingizmi?» so'rovlarini va rahbarlar guruhiga kunlik hisobotni yozadi).

**Sozlash (bir marta):**

1. **Lidlar guruhi.** Botni kanalning izohlar guruhiga (masalan, «KOMMENTARIYA TA LIDLAR») qo'shing va **admin** qiling — huquq belgilash shart emas, lekin admin bo'lmasa bot reaksiyalarni ko'rmaydi. Bot sizga lichkada «Bu guruh nima uchun?» deb so'raydi → **📥 Lidlar** → **✅ Tayyor**.
2. **Rahbarlar guruhi.** Botni rahbarlar guruhiga qo'shing (admin shart emas) → **👔 Rahbarlar** → **✅ Tayyor**. Kunlik hisobot shu guruhga keladi; bunday guruh bo'lmasa — sizga lichkada.
3. **Operatorlar.** Mini App → Hisobotlar → Yana → Operatorlar → «+ Qo'shish»: Telegram username (yoki ID) va ism. Ro'yxatda yo'q odam qo'ng'iroq qilsa, hisobotda «➕ Ro'yxatda yo'q» qatorida ko'rinadi (bir bosishda operator yoki istisno qilinadi). Har operator botga bir marta `/start` bossin — belgilanmagan lidlar haqida eslatma oladi (AI bo'limi ochilmaydi). Botni avval ochgan operator ro'yxatga qo'shilishi bilan salom xabarini oladi va darrov ulanadi. **Administrator** — operatorlar ro'yxatida «Administrator» tumbleri yoqilgan xodim: jadvalda operatorlar bilan birga sanaladi, ismi yonida `*` (Mini App va Excel'da «admin»).
4. **Rahbarlar kirishi.** Mini App → Hisobotlar → Yana → Sozlamalar → «Kirish · rahbarlar»: qo'shilgan rahbar botni ochganda «📊 Hisobotlar» tugmasini oladi va faqat shu bo'limni ko'radi, sozlamalarni o'zgartira olmaydi. Parol kerak emas. Rahbar lidni o'zi belgilasa (reaksiya yoki izoh), hisobotda sanaladi — operatorlar jadvalidan alohida «👔 Rahbar: Ism — N ta lid» qatorida (istisnolar ro'yxatida bo'lsa — sanalmaydi).
5. **Hammasini bitta xabarda.** Botga `/xodimlar` → bot joriy ro'yxatni ko'rsatadi → keyingi xabarda (yoki `/xodimlar` bilan bir xabarda) har qatorga bitta odam: `@malika_op — Malika — operator`, `@dilnoza_admin — Dilnoza — admin`, `@akmal_boss — Akmal aka — rahbar`. Username o'rniga t.me havola yoki Telegram ID ham bo'ladi; rol yozilmasa — operator; `rahbar` (yoki `direktor`); `istisno` — sanalmaydi, `o'chir` — ro'yxatlardan olib tashlash; boshqa so'z — **bo'lim nomi** (`@baxtiyor_smm — Baxtiyor — Marketing`): lidni belgilasa — hisobotda «🧑‍💼 Marketing» qatorida, Mini App'ga kirmaydi. **Ikki akkaunt** (shaxsiy va ish): bir qatorda `@shaxsiy @ish — Ism — rol` yoki ikki qatorda bir xil ism — hisobotda bitta odam, bitta lid bir marta sanaladi. Bot har qator natijasini qaytaradi (qo'shildi / yangilandi / o'qilmadi). **Username'i yo'q xodim** (faqat telefon raqami bor) — uning profilida «Поделиться контактом» → shu botni tanlang: bot «🎧 Operator / ⭐ Administrator / 👔 Rahbar / 🚫 Istisno», mavjud bo'limlar, «🔗 … akkaunti» (shu odamning ikkinchi akkaunti) va «✏️ Boshqa ism» tugmalarini chiqaradi; ism — kontakt nomining birinchi so'zi (kirillcha bo'lsa — lotinchaga o'giriladi). Telefoni ham yashirin bo'lsa — `/xodimlar` dan keyin uning biror xabarini botga uzating (forward) yoki u lidga belgi qo'ygach Mini App → Hisobotlar → Yana → Operatorlar → «Ro'yxatda yo'q» → bosing → «Kimning akkaunti?». Telefon raqami bilan yozilgan qator qabul qilinmaydi — bot raqam orqali odamni topa olmaydi.
5. **«📊 Batafsil» tugmasi (ixtiyoriy).** Kunlik hisobot ostida Mini App'ni o'sha kun bilan ochadigan tugma: @BotFather → botingiz → Bot Settings → Configure Mini App → Enable Mini App → `WEBAPP_URL` manzili. Bot buni o'zi aniqlaydi (10 daqiqagacha), qayta ishga tushirish shart emas.

**Statuslar** (Mini App → Hisobotlar → Yana → Sozlamalar'da qo'shiladi va o'zgartiriladi): 👍 keladi · 👎 kelmaydi · 🆒 ko'tarmadi · 🤔 o'ylayapti · 🤝 Telegram'dan yozadi · 💔 umuman yo'q. Operator lid postiga shu emojini bosadi yoki izoh yozadi. Izohni AI (`REPORT_MODEL`, standart Haiku 5.5) o'qib, statusni, rad sababini va qayta qo'ng'iroq vaqtini ajratadi; izoh tahlilida telefon raqamlar AI'ga yuborilmaydi (siz AI'dan hisobot so'raganingizda esa — to'liq ma'lumot, rahbarlarga — raqamlarsiz, pastda «AI'dan hisobot so'rash»). Reaksiya va izoh mos kelmasa, eng so'nggisi olinadi (hisobotda «⚠️ Ziddiyat»). Bir odam bir lidni bir marta sanaydi. Har statusga «qayta qo'ng'iroq» vaqtini berish mumkin (v1.17; standart 🆒 — 3 soatdan keyin, 🤔 — ertasi kuni; 👍 kabi asosiy natijada — yo'q) — pastda «Qayta qo'ng'iroq navbati».

**Kunlik hisobot:** standart 19:00, dushanba–shanba (2 daqiqa kutib yig'iladi — so'nggi daqiqadagi belgilar ham kirsin). Davr — oldingi hisobot vaqtidan shu vaqtgacha (yakshanba dushanba hisobotiga qo'shiladi). Hisobot jadvali rasm bo'lib keladi (v1.12; guruhda rasm yuborish taqiqlangan bo'lsa yoki Sozlamalar'da «Rasm ko'rinishida» o'chirilsa — matn), ostida qisqa matn; Arxivda — to'liq matn. Ichida: operatorlar jadvali — faqat qo'ng'iroq qilganlar (v1.14: 0 ta bo'lsa ko'rinmaydi, JAMI — hammasi; Excel'da ham shunday, Mini App va AI'da esa hamma operator bor) (jami lid va har status soni; administrator ismi yonida `*`, rasmda — «admin»), lidni belgilagan rahbarlar (👔) va boshqa bo'limlar (🧑‍💼 Marketing…) ro'yxatdagi ismi bilan, ro'yxatda yo'qlar, yangi va belgilanmagan lidlar, kurslar bo'yicha 👍, izohlardan rad sabablari va qayta qo'ng'iroq so'raganlar; vaucher guruhi ulangan bo'lsa — «📄 Vaucher: N ta yuborildi — kim nechta, ✅ tasdiqlandi …» (pastda «Vaucherlar»). Bot o'chiq paytda o'tib ketgan hisobot ishga tushgach «kechikib yuborildi» belgisi bilan keladi (36 soatgacha). Rahbarlar guruhiga yuborib bo'lmasa (bot chiqarilgan), hisobot sizga keladi; tarmoq yoki Telegram'ning vaqtinchalik xatosida 5 daqiqadan keyin qayta uriniladi (6 martagacha, keyin — sizga), hisobot olgan guruhga ikkinchi marta bormaydi. Bir kunga bitta kunlik hisobot: vaqtni o'zgartirsangiz, o'sha kun hisoboti qayta kelmaydi. Vaqt, kunlar, eslatma va ish vaqti — Mini App → Hisobotlar → Yana → Sozlamalar.

**Eslatma:** yangi lidni 30 daqiqa ichida hech kim belgilamasa (reaksiya yoki izoh), `/start` bosgan operatorlarga lichkada havolalar bilan eslatma boradi — faqat ish vaqtida (09:00–19:00) va hisobot kunlarida, kamida 15 daqiqa oralig'ida (yangi lidlar bitta xabarda). Kechqurun va dam kunlari tushgan lidlar keyingi ish kuni ertalab sanasi bilan eslatiladi. Lid postidan boshqa xabarlarga (e'lon, savol, raqamsiz rasm yoki hujjat, kanal e'loni, stiker) qo'yilgan reaksiya qo'ng'iroq hisoblanmaydi.

**Mini App → Hisobotlar:** «Bugun» — jonli holat va oldingi kunlar («Yangi lidlar» va «Belgilanmagan» bosilsa — o'sha lidlar); «Lidlar» (v1.24) — lidlar ro'yxati, karta va qayta qo'ng'iroq navbati; «Vazifalar»; «Arxiv» — yuborilgan kunlik hisobotlar, haftalik va oylik Excel, kundalik va tavsiyalar (faqat egasi); «Yana» — Operatorlar (ro'yxat va natijalar), Vaucherlar, Reklama, tezkor amallar va Sozlamalar (faqat egasi: guruhlar, statuslar, hisobot vaqti, kundalik va Excel, rahbarlar, istisnolar va holat). Batafsil — pastda «Hisobotlar ilovada». Chatda: `/hisobot` — hozirgi holat va «Rahbarlarga yuborish» (19:00 dan yarim tungacha — bugungi tugagan hisobot); `/guruhlar` — guruhlar turini o'zgartirish; `/xodimlar` — operator, administrator va rahbarlarni bitta xabar bilan qo'shish.

**Xarajat:** izoh tahlili arzon modelda (100 ta izoh ≈ $0.01 dan kam), `/xarajat` da «📊 Guruh tahlili» qatorida ko'rinadi.

## Vazifalar

Vazifani faqat siz (egasi) berasiz — xabar **`#vazifa`** yoki **`Vazifa:`** bilan boshlanadi (belgisiz xabar vazifa emas):

- `#vazifa @malika_op ertaga 15:00 gacha oylik hisobotni topshirsin`
- `Vazifa: @sardor_op har dushanba 10:00 da lidlar ro'yxatini tekshirsin` (takroriy)
- guruhda odamning xabariga reply qilib: `#vazifa jumagacha shartnomani tayyorlang`

**Sozlash:** botni vazifalar beriladigan guruhga qo'shing va admin qiling (aks holda `#vazifa` xabarlarini ko'rmaydi; adminsiz faqat `/vazifa …` buyrug'i ishlaydi) → lichkada **📋 Vazifalar** → **✅ Tayyor**. Bir guruh bir nechta turda bo'lishi mumkin (masalan, rahbarlar guruhi ham vazifalar guruhi).

**Qanday ishlaydi:**
- Bot xabaringizga ✍️ qo'yadi va sizga lichkada tasdiq yuboradi (ijrochi, vazifa, muddat; **🗑 Bekor qilish**). Muddat va takrorni arzon AI ajratadi; muddat aytilmasa — keyingi ish kuni 18:00 qo'yiladi va tugmalar bilan o'zgartirasiz (Bugun / Ertaga / 3 kun / 1 hafta).
- Botga lichkada yozilgan vazifa so'rovi ijrochi a'zo bo'lgan «📋 Vazifalar» guruhiga chiqadi.
- Muddatida (faqat ish vaqtida) bot guruhda ijrochini @ bilan belgilab so'raydi: **✅ Ha** — vazifa yopiladi, sizga xabar keladi; **❌ Yo'q** — 3 soatdan keyin yana so'raydi (har 3-«Yo'q»da sizga xabar). Javob bo'lmasa 2 soatdan keyin yana; 3 marta javobsiz qolsa — sizga xabar (**🔔 Yana so'rash / ✅ Bajarildi / 🗑 Bekor**), so'rash to'xtaydi.
- Tugmalarni faqat ijrochi (yoki siz) bosa oladi; boshqalarga «Bu savol … uchun» deb chiqadi.
- Takroriy vazifa: so'rov chiqqanda (yoki shu nusxa yopilganda) keyingi nusxasi yaratiladi; bot o'chiq turgan kunlar uchun eski so'rovlar yog'ilmaydi. **✅ Bajarildi** — shu nusxa yopiladi, keyingisi o'z vaqtida; **⏹ Takrorni to'xtatish** — shu nusxa qoladi, keyingilari bo'lmaydi; **🗑 Bekor qilish** — vazifa butunlay to'xtaydi.
- Lichkada «Vazifa:» bilan boshlangan xabar faqat @username bo'lsa vazifa (aks holda odatdagi savol sifatida AI'ga ketadi); uzatilgan (forward) xabarlar vazifa bo'lmaydi. `/vazifa@boshqa_bot` — boshqa botga buyruq, e'tiborsiz.
- Mavzuli (forum) guruhda so'rov vazifa berilgan mavzuga chiqadi. Vazifa xabari va so'rovlarga qo'yilgan reaksiyalar call center hisobotida qo'ng'iroq sanalmaydi.

**Mini App → Hisobotlar → Vazifalar:** ochiq / bajarilgan / bekor qilingan ro'yxat, holati (kutilmoqda, so'raldi, «Yo'q» dedi, javob yo'q, muddati o'tgan), tarixi. Siz qo'shasiz, muddatni o'zgartirasiz, yopasiz, hozir so'ratasiz; rahbarlar faqat ko'radi. Ovozli vazifa hozircha yo'q — faqat matn.

## Kundalik va Excel hisobot

**Kundalik** (faqat sizga, lichkada) — har ish kuni 20:00 da: call center raqamlari (bugungi hisobot davri: qo'ng'iroqlar, natijalar, yangi va belgilanmagan lidlar, eng faol operatorlar) va vazifalar (bugun bajarilgani va berilgani, muddati o'tgani, javob bermayotganlar, «Yo'q» javoblari, yaqin muddatlar). Bot o'chiq bo'lsa — 4 soat ichida (yarim tundan oshsa ham, o'sha kun nomi bilan) keladi, undan kech bo'lsa — o'sha kungi kundalik kelmaydi. Hozirgi holat — `/kundalik` yoki Mini App → Hisobotlar → Yana → «Kundalik».

**Excel hisobot** — har dushanba 09:00 da o'tgan hafta, oyning 1-sanasi 09:00 da o'tgan oy. Rahbarlar guruhiga — telefon raqamlari yashirilgan nusxa (`+998 90 ***-**-67`; izoh va vazifa matnidagi raqamlar ham), sizga lichkada — to'liq nusxa. Varaqlar: **Umumiy** (asosiy ko'rsatkichlar, operatorlar jadvali, kurslar, rad sabablari), **Kunlar** (har kungi hisobot davri), **Lidlar** (sana, ism, telefon, yosh, tuman, kurs, so'nggi natija, kim belgiladi, so'nggi izoh, havola; v1.17: **Vaucher** — lid vaucherga yuborilgan bo'lsa, «📤 yuborildi · sana»), **Vazifalar**. Davr — kunlik hisobotlar davrlarining yig'indisi, shuning uchun raqamlar kunlik hisobotlar qoidasida (bir davrda bitta lid bir operatorga bir marta). Fayl kimgadir yetmasa (masalan, guruhga), faqat o'shanga qayta uriniladi — boshqalarga ikki marta bormaydi; sizga bir marta xabar keladi. Bot o'chiq bo'lsa — haftalik 2 kun, oylik 5 kun ichida yetkaziladi; v1.9 o'rnatilgunga qadar o'tgan davrlar avtomatik kelmaydi. Rahbarlar nusxasida ism, tuman, izoh kabi har qanday matndagi telefon raqamlari ham yashiriladi.

**Qo'lda:** `/excel` → o'tgan / shu hafta, o'tgan / shu oy (sizga to'liq nusxa); istalgan kunlar oralig'i (100 kungacha) — Mini App → Hisobotlar → Yana → «Excel — ixtiyoriy davr» (v1.24). **Mini App → Hisobotlar → Arxiv:** kunlik hisobotlar (bosilsa — o'sha kun), haftalar va oylar (natijalar + «📤 Excel'ni chatga yuborish»; rahbarga telefonlari yashirilgan nusxa keladi), kundaliklar (faqat siz). Vaqtlar va yoqish/o'chirish — Sozlamalar → «Kundalik va Excel».

## Vaucherlar

Xodimlar alohida guruhga kimni kasb-hunar vaucheriga (sertifikat.mehnat.uz) yuborganini yozadi va rasm (skrinshot, hujjat surati) tashlaydi — bot hammasini o'qiydi va AI bilan ro'yxat qiladi.

1. Botni vaucher guruhiga qo'shing va **admin** qiling (huquqlar shart emas — admin bo'lmasa oddiy xabarlarni ko'rmaydi). Bot sizdan guruh turini so'raydi — **📄 Vaucherlar** ni belgilang (keyin ham: /guruhlar yoki Mini App → Hisobotlar → Yana → Sozlamalar → guruhlar).
2. Har xabar va rasmni AI (`REPORT_MODEL`, standart Haiku 5.5 — rasmlarni ham o'qiydi) tahlil qiladi: **F.I.Sh., telefon, kurs, tuman, mahalla, JSHSHIR / pasport, vaucher raqami** (masalan, 261-190757) va **holati** — 📤 yuborildi, ✅ tasdiqlandi, ❌ rad etildi, 📚 o'qiyapti, 🎓 tugatdi. Kim yubordi va qachon — xabarning o'zidan. Albom (bir nechta rasm) — bitta post. Holat — post ostidagi javobdan («tasdiqlandi») yoki ism bilan yozilgan keyingi xabardan; holat o'zgarsa, izoh ham yangilanadi (v1.21.1).
   **To'ldirilgan forma rasmi = 📤 yuborildi** (v1.21.1): xodim sertifikat.mehnat.uz formasini ataylab «Oferta talablariga roziman» belgilanishidan va «Ariza yuborish» bosilishidan oldin suratga oladi (keyin ekranda fuqaro ma'lumotlari qolmaydi). Shuning uchun oferta / tugma haqida izoh yozilmaydi va «📝 boshqa» qilinmaydi; v1.21.2 dan «tasdiqlash skrinshotda yo'q», «tasdiqlanishi noma'lum», «ariza formasi to'ldirilgan», v1.21.3 dan «ariza ma'lumotlari kiritilgan» kabi tavsiflar ham yozilmaydi — ariza saytga tushganini sayt ro'yxati va /solishtir tekshiradi. Haqiqiy muammo (rad etildi, hokimda qoldi, imzolanmagan, saytdagi xato) izohda qoladi. Kunlik tavsiya, AI suhbati va izohlar tahlili ham buni muammo demaydi. Eski yozuvlar yangilangandan keyin bir marta tuzatiladi (v1.21.2 va v1.21.3 da — yana bir martadan, qolgan tavsiflar va siz tasdiqlagan yozuvlar uchun): avval baza nusxasi (`data/backups/oferta-fix-….db`), keyin sizga o'zgargan yozuvlar ro'yxati keladi; tasdiqlangan / rad etilgan holatlarga tegilmaydi, hech narsa o'chirilmaydi.
3. Bitta odam bir marta sanaladi: F.I.Sh. (kirill / lotin, so'zlar tartibi va otasining ismi farqsiz) yoki JSHSHIR bo'yicha taniladi; faqat telefon mos kelishi yetmaydi. Qayta yozilsa — yangi odam emas, ma'lumoti to'ldiriladi.
   **Vaucher deb faqat ismdan tashqari telefon (kamida 9 raqam), JSHSHIR, pasport yoki vaucher raqami bor yozuv sanaladi** (v1.16.1). Faqat ism (masalan, «qaysilari biziki?» deb tashlangan ro'yxat rasmi) — bazada qoladi, lekin hisobot, /vaucher, AI javoblari, kunlik tavsiya va reklamadagi vaucher narxida sanalmaydi; /vaucher'da alohida: «⚠️ ma'lumot yetarli emas: N ta». Keyin telefon yoki JSHSHIR qo'shilsa — o'zi sanala boshlaydi. «-», «yo'q», «null» — bo'sh qiymat.
4. **Kunlik hisobotda** (rasm ostidagi matnda): «📄 Vaucher: 5 ta yuborildi — Malika 3, Dilnoza 2 · ✅ tasdiqlandi 2». Hisobotdan oldin davr oxirigacha yozilgan xabarlar tahlil qilib olinadi.
5. **/vaucher** — bugun, shu hafta, shu oy (kalendar kunlar), kim ko'p yubordi, tahlil navbati. Mini App → Hisobotlar → Yana → «Vaucherlar» (v1.24) — shu raqamlar, davr va holat bo'yicha ro'yxat, qidiruv, har odamning kartasi. **AI'dan so'rash**: «bu hafta kimlarni vaucherga yubordik?», «Malika nechta odam yubordi?», «kimlar rad etildi va nega?» — ro'yxat F.I.Sh., telefon, kurs, holati va xabarga havola bilan. Rahbarlarga telefonlar yashirilgan, JSHSHIR va pasport ko'rsatilmaydi.

**Lid → vaucher (v1.17):** vaucherga yuborilgan odam lidlar guruhidagi lidi bilan bog'lanadi — telefon emas, **F.I.Sh.** bo'yicha: lidda ism va familiya bo'lsa — so'zlari vaucherdagi F.I.Sh. ichida (kirill / lotin, tartib farqsiz); lidda faqat ism bo'lsa — telefon ham mos kelsa yoki shu ismli vaucher bitta bo'lsa. Lid vaucherdan oldin (120 kun ichida) tushgan bo'lishi kerak. Natija: /vaucher'da «🔗 Shu oy lidlardan: 7 ta (Malika 4, Sardor 3) · boshqa manbadan: 2», kunlik hisobotda «· lidlardan N», AI javoblarida (lid qachon tushgan, kim birinchi qo'ng'iroq qilgan) va Excel «Lidlar» varag'ida «Vaucher» ustuni. Faqat ism yozilgan vaucher yozuvlari bog'lanmaydi.

**Eski xabarlar** (bot guruhga qo'shilishidan oldingilari — Telegram botlarga tarixni bermaydi): kompyuterdagi **Telegram Desktop**'da guruhni oching → ⋮ → **Export chat history** → «Photos» belgilangan, Format: **JSON** → Export. Chiqqan papkani ZIP qiling va botga yuboring (fayl nomi «ChatExport…» bo'lsa — darhol taniydi; boshqa nom bo'lsa — avval /vaucher). Telegram botlar 20 MB dan katta faylni yuklab ololmaydi — katta bo'lsa «From / To» sanalari bilan bo'lib (masalan, oyma-oy) yoki rasmlarsiz eksport qiling. Bot nechta xabar va rasm qabul qilganini, taxminiy vaqt va xarajatni aytadi, tahlil tugagach xabar beradi; avval qo'shilgan xabarlar takrorlanmaydi. Eksport rasmlari faqat tahlil uchun saqlanadi va keyin o'chiriladi. Xarajat kam (arzon model; importda bot taxminiy summani oldindan aytadi) — `/xarajat` da «📊 Guruh tahlili» qatorida.

## sertifikat.mehnat.uz bilan solishtirish

«Qaysilari biziki?» savoliga aniq javob (v1.18, faqat siz):

1. Botga `/solishtir` (`/compare`) yozing va 15 daqiqa ichida tizimdan yuklagan ro'yxatni yuboring: **Excel (.xlsx)**, CSV yoki saytdan «Excel» deb saqlangan HTML-jadval. Fayl izohiga `/solishtir` yozsangiz — darrov. Ro'yxat rasmi yoki skrinshoti ham bo'ladi (albom — bir nechta rasm birga): uni AI (`REPORT_MODEL`) o'qiydi, Excel'dan kamroq aniq. Eski `.xls` (Excel 97–2003) — Excel'da ochib, `.xlsx` qilib saqlang.
2. Ustunlarni bot sarlavhadan o'zi topadi: F.I.Sh. (yoki Familiya + Ismi + Otasining ismi), JSHSHIR, pasport, telefon, vaucher raqami, holat, ariza sanasi, tuman, kasb.
3. Har odam vaucher guruhi yozuvlari va lidlar bilan solishtiriladi, **telefonning o'zi yetmaydi**: JSHSHIR, pasport yoki vaucher raqami teng — o'sha odam (JSHSHIR har xil — boshqa odam); F.I.Sh. — kamida 2 so'z (kirill / lotin, so'zlar tartibi, «qizi / o'g'li», h/x va q/k farqsiz; bitta so'zda bir-ikki harf farqi mumkin, lekin Karimov ↔ Karimova — boshqa odam); bizda faqat ism bo'lsa — telefon ham mos kelsa (lidda — ro'yxatda shu ismli odam bitta bo'lsa ham). Lid ariza sanasidan oldin, 120 kun ichida tushgan bo'lishi kerak. Faqat ism yozilgan vaucher yozuvlari bog'lanmaydi — izohda ko'rsatiladi.
4. **Bazada yangilanadi** (faqat ishonchli moslikda — JSHSHIR / raqam yoki to'liq F.I.Sh.): tizimdagi holat (✅ tasdiqlandi, 📚 o'qiyapti, 🎓 tugatdi, ❌ rad etildi) va bo'sh JSHSHIR / pasport / vaucher raqami / telefon. Kunlik hisobotda alohida: «🔄 tizimdan: 📚 o'qiyapti 5». Shu ro'yxat qayta yuborilsa — takrorlanmaydi.
5. **Natija:** chatda xulosa (nechtasi biziki, kim yubordi, lidga kim qo'ng'iroq qilgan, biznikilarning tizimdagi holati) va Excel: «Solishtirish» — ro'yxatning har qatori (Bizniki — Ha / Yo'q, qayerdan, yuborgan, lid, izoh — nima bo'yicha mos keldi); «Ro'yxatda yo'q» — ro'yxat sanalari oralig'ida guruhda yozilgan, lekin tizimda topilmaganlar (ro'yxat bitta tuman yoki holat bo'yicha filtrlangan bo'lsa, bot buni aytadi).

Excel bot ichida o'qiladi — shaxsiy ma'lumot AI'ga ketmaydi (rasm bo'lsa — rasm AI'ga ketadi, xarajat «📊 Guruh tahlili» qatorida).

## Qayta qo'ng'iroq navbati

Operator lidga qayta qo'ng'iroq qilishi kerak bo'lsa, bot buni o'zi eslab qoladi (v1.17):

1. **Izohdan:** «ertaga 15:00 da qilaman», «dushanba ertalab», «2 soatdan keyin», «kechqurun», «23-oktabr» — AI izohdan vaqtni oladi (aniq soat bo'lmasa: ertalab 10:00, tushdan keyin 14:00, kechqurun 17:00; ruscha ham tushunadi). Vaqt aytilmasa yoki 14 kundan uzoq bo'lsa — statusdagi vaqt olinadi.
2. **Statusdan:** 🆒 ko'tarmadi — 3 soatdan keyin, 🤔 o'ylayapti — ertasi kuni (Mini App → Hisobotlar → Yana → Sozlamalar → Statuslar → «Qayta qo'ng'iroq»: yo'q, 1, 2, 3 soat, ertasi kuni, 2 kun).
3. Vaqt ish vaqtiga to'g'rilanadi (kechqurun yoki dam kuni bo'lsa — keyingi ish kuni 09:00). Vaqti kelganda **o'sha operatorga lichkada** eslatma: lid ismi, kursi, nima deb yozgani va havola. Operator botni ochmagan (/start bosmagan) bo'lsa, eslatma yetmaydi — kundalikda shu haqda yoziladi.
4. Operator lidga yangi belgi qo'ysa (reaksiya yoki izoh) — bajarildi; 👍 kabi asosiy natija — navbatdan chiqadi. 15 daqiqa ichida o'zgartirilgan belgi bajarilgan hisoblanmaydi (shunchaki tuzatish).
5. **Kunlik hisobotda:** «🔁 Qayta qo'ng'iroq: 9/12 bajarildi · qolgan: Malika 2, Sardor 1». **Kundalikda** (sizga): bugun nechtasi vaqti kelgani, qilingani, qolgani va ertangi reja. `/qayta` — hozirgi navbat; Mini App → Hisobotlar → Lidlar → «Qayta qo'ng'iroq» (v1.24) — vaqti o'tgan, bugungi va keyingi kunlardagi va'dalar, bosilsa — lid kartasi. AI'dan: «bugun qayta qo'ng'iroqlar bajarildimi?».

Bot o'rnatilgandan keyingi belgilar navbatga tushadi (eski tarix emas). Istisnodagi odamlar sanalmaydi. Vaqti o'tganiga 7 kundan oshgan va'da «eskirgan» hisoblanadi (v1.24.1): `/qayta` va ilovadagi navbatda ko'rsatilmaydi (soni alohida yoziladi), bazada qoladi. Eslatmani o'chirish — Sozlamalar → «Qayta qo'ng'iroq eslatmasi».

## Kunlik tavsiya

Har ish kuni (hisobot kunlari) **20:30** da sizga lichkada «💡 Kunlik tavsiya» keladi: eng kuchli model (`ADVICE_MODEL`, standart **Fable 5.2**) botdagi ma'lumotni ko'rib chiqadi va ertadan nimani o'zgartirish kerakligini raqamlarga tayanib yozadi.

**Nimani ko'radi:** shu kungi hisobot (operatorlar, statuslar, kurslar, rad sabablari), shu kungi lidlar va operator izohlari, lid tushgandan birinchi qo'ng'iroqqacha daqiqalar, so'nggi 14 kun dinamikasi, so'nggi 30 kun kesimlari (kurs, tuman, yosh, soat, hafta kuni, operator), ulangan guruhlardagi shu kungi yozishmalar, vaucherga yuborilganlar, vazifalar, xodimlar va guruhlar holati, oldingi kunlardagi o'z tavsiyalari (takrorlamaslik uchun).

**Nima yozadi:** 🎯 asosiy xulosa · 📣 reklama — qaysi kurs, hudud, yosh yoki soatni kuchaytirish, nimani kamaytirish, qaysi mavzuda yangi reklama yoki post kerak (lidlarning savol va e'tirozlaridan) · 📞 call center — operatorlar ismi bilan: tezlik, belgilanmagan lidlar, qayta qo'ng'iroqlar · 📄 vaucher · 📋 vazifalar · ⚠️ e'tibor bering. Operatorlarga aytadigan gap bo'lsa — **alohida xabar**: uni call center guruhiga uzatasiz (forward); operatorlarga bot o'zi yubormaydi.

**Reklama xarajati:** Meta Ads ulangan bo'lsa (v1.16, pastda «Reklama nazorati») — AI sarf, lid, «keladi» va vaucher narxini kampaniya, ad set va reklama bo'yicha ko'rib, qaysi reklamaga byudjet qo'shish, qaysini kamaytirish yoki to'xtatishni nomi bilan aytadi; v1.20 dan kesimlarni ham ko'radi — qaysi yosh, jins, hudud, joylashuv yoki soatni kuchaytirish va qaysini chiqarish; ulanmagan bo'lsa — lidlar oqimi va natijasidan xulosa qiladi. Modelga telefon raqamlar, JSHSHIR va pasport yuborilmaydi.

**Boshqarish:** `/tavsiya` — so'nggi tugagan hisobot kuni bo'yicha (tayyor bo'lsa — saqlangani, bepul; «🔄 Qayta tahlil qilish» tugmasi — yangidan); `/tavsiya bugun` — kun tugamasdan, hozirgi holat; `/tavsiya 21:00` — vaqtini o'zgartirish; `/tavsiya o'chir` / `/tavsiya yoq`. Mini App → Hisobotlar → Yana → «AI tavsiya» — hozir olish (v1.24); vaqti va yoqish — Yana → Sozlamalar → «Kunlik tavsiya (AI)»; o'tgan tavsiyalar — Arxiv → «Tavsiya». Vaqt hisobot vaqtidan oldin bo'lsa (masalan, 09:00) — oldingi hisobot kuni bo'yicha keladi. Bot o'chiq bo'lsa — 4 soat ichida keladi.

**Davomi:** tavsiya xabariga javob (reply) qilib yozing — «reklama matnini yozib ber», «Malikaga nima deyay?» — AI shu tavsiya va hisobot vositalari bilan davom ettiradi. «Kechagi tavsiyada nima deyilgan edi?» degan savolga ham javob beradi.

**Xarajat:** bitta tahlil taxminan $0.3–0.7 (Fable 5.2: kirish $8, chiqish $40 / 1M token; fikrlash ham chiqishga kiradi), oyiga taxminan $8–18. Aniq summa — har tavsiya ostida va `/xarajat` da «💡 Kunlik tavsiya» qatorida. Fable 5.2 ishlamasa (masalan, API kalitga ruxsat yo'q) — botning asosiy modeli tayyorlaydi va xabarda aytiladi; kredit tejamkor rejim chegarasiga yetsa — tejamkor model. Model va fikrlash darajasi `.env` da: `ADVICE_MODEL` (standart `claude-fable-5-2`) va `ADVICE_EFFORT` (`low` / `medium` / `high`, standart `high`).

## Reklama nazorati

Ikki qism: **lid oqimi nazorati** (kalitsiz, darrov ishlaydi) va **Meta Ads** (ixtiyoriy, `.env` da kalit bilan). Hammasi faqat sizga ko'rinadi — rahbarlar guruhidagi hisobotga chiqmaydi. Holat va qisqa xulosa — `/reklama` yoki Mini App → Hisobotlar → Yana → «Reklama» (v1.24).

**Lid kelmay qolsa.** Ish kunlari, ish vaqtida (Mini App → Hisobotlar → Yana → Sozlamalar → «Ish vaqti») bot lidlar guruhiga ariza tushishini kuzatadi. Odatdagi oqimni o'zi biladi: so'nggi 14 ish kunida har soatda o'rtacha nechta lid tushgan. Jimlik shu oqimga ko'ra tasodif bo'lolmaydigan darajada cho'zilsa (masalan, soatiga 2 ta lid tushadigan bo'lsa — taxminan 2 soat 20 daqiqa), sizga xabar keladi: «⚠️ Lid kelmay qoldi — 10:05 dan beri…». Lidlar yana tushsa — «✅ Lidlar yana tushyapti, tanaffus 2 soat 55 daqiqa». Har jimlik uchun bitta xabar. Lid kam tushsa (14 kunda 20 tadan kam) ogohlantirmaydi — tanaffuslar oddiy hol. O'chirish: `/reklama o'chir` yoki Mini App → Hisobotlar → Yana → Sozlamalar → «Reklama nazorati».

**Meta Ads** (faqat o'qish — bot reklamani o'zgartirmaydi):
- `/reklama` — bugun, kecha, 7 va 30 kun: sarf, Meta bo'yicha lidlar (forma to'ldirilgani), guruhga tushgan lidlar, «keladi» va vaucher — har birining narxi bilan; eng ko'p sarflangan kampaniyalar; muammoli reklamalar.
- **Ogohlantirish** (30 daqiqada bir tekshiradi): reklama, ad set yoki kampaniya rad etilsa yoki muammoli bo'lsa, kabinet bloklansa yoki to'lov muammosi bo'lsa, xarajat chegarasining 90% i ishlatilsa — har muammo bir marta.
- **Kundalik** (20:00) — «📣 Reklama» bloki: bugun va 7 kun; Meta'da lid ko'p, guruhga kam tushgan bo'lsa — «forma → Telegram ulanishini tekshiring».
- **Kunlik tavsiya** (20:30) — AI kampaniya, ad set va reklamalar bo'yicha raqamlarni ko'radi va byudjet haqida aniq tavsiya beradi.
- **Kesimlar (v1.20)** — `/reklama` da «👥 Kimga arzon (7 kun)»: yosh, jins, joylashuv (Instagram Reels, Stories, Facebook lenta), hudud va soat bo'yicha Meta lid narxi va sarf ulushi, eng arzoni qalin. `/reklama kesim` — batafsil (platforma va qurilma bilan; soat — kabinet vaqti, 3 soatlik bloklar), `/reklama kesim 30` — 30 kun. Kesimlar faqat Meta ma'lumoti: guruhga tushgan lid va «keladi» kesimga bo'linmaydi (ular uchun hisobotdagi kurs, tuman, yosh kesimlari); 3 tadan kam lidli kesimdan xulosa qilmang. Kunlik tavsiya 7 va 30 kunlik kesimlarni ham ko'radi.
- **Lid kelmay qolganda** — xabarda sabab ham: kabinet holati, bugungi sarf, Meta bo'yicha lidlar.
- **AI'dan so'rang:** «bu hafta reklamaga qancha ketdi?», «qaysi kampaniyada keladi narxi arzon?», «rad etilgan reklama bormi?», «qaysi yoshda lid arzon?», «Reels yaxshimi yoki Stories?».

Meta kunlari — kalendar kunlar, reklama kabineti vaqti bilan (kabinet vaqti bot vaqtidan farq qilsa, bot buni yozadi). «Keladi» va vaucher narxi — o'sha kunlarda tushgan lidlardan nechtasi shu natijaga yetgani bo'yicha. Meta API bepul; AI xarajati qo'shilmaydi (faqat kunlik tavsiya ma'lumoti biroz kattalashadi).

**Ulash** (bir marta, ~10 daqiqa; Meta Business Suite'da admin bo'lishingiz kerak):
1. [business.facebook.com](https://business.facebook.com) → ⚙️ Sozlamalar (Settings) → Foydalanuvchilar → **Tizim foydalanuvchilari** (System users) → Qo'shish: nomi «TTA Yordamchi», rol — **Xodim** (Employee).
2. Uning yonidagi ⋯ → **Aktivlarni biriktirish** (Assign assets) → Reklama kabinetlari → kabinetingiz → **«Ko'rsatkichlarni ko'rish»** (View performance) → Saqlash.
3. **Token yaratish** (Generate new token) → Meta ilovangizni tanlang (yo'q bo'lsa: [developers.facebook.com](https://developers.facebook.com) → My Apps → Create App → Business) → muddati: **Hech qachon** (Never) → ruxsat: **ads_read** → Yaratish → tokenni nusxalang (qayta ko'rsatilmaydi).
4. Kabinet raqami: Ads Manager manzilidagi `act=` dan keyingi raqam (yoki kabinet nomi ostidagi ID).
5. Serverdagi `.env` ga yozing va konteynerni qayta yarating (`docker compose up -d --force-recreate`):
   ```
   META_ACCESS_TOKEN=EAAG...
   META_AD_ACCOUNT_ID=act_1234567890
   ```
6. Botda `/reklama` — kabinet nomi va bugungi sarf chiqsa, ulandi.

**Kabinet biznes portfelioda bo'lmasa** (shaxsiy reklama kabineti): tizim foydalanuvchisi uni ko'rmaydi — 60 kunlik token oling: [developers.facebook.com](https://developers.facebook.com) → Tools → Graph API Explorer → ilovangiz → ruxsat **ads_read** → Generate Access Token → token yonidagi ℹ️ → «Открыть в инструменте маркеров доступа» → **Продлить маркер доступа** (Extend). Shu tokenni yuqoridagidek `.env` ga yozing. Muddati tugashidan oldin shu yo'l bilan yangilang; tugasa bot sizga aytadi.

Ixtiyoriy: `META_APP_SECRET` — ilova sozlamasida «Require App Secret» yoqilgan bo'lsa (ilovaning App Secret'i); `META_API_VERSION` — Graph API versiyasi (standart `v26.0`, eskirsa yangisini yozing). Token faqat serverdagi `.env` da turadi — botga yoki chatga yozmang. Xato bo'lsa (token eskirgan, ruxsat yetmaydi, kabinet topilmadi) bot sizga sutkada bir marta aytadi; `.env` dagi yozuv noto'g'ri bo'lsa bot ishlayveradi, `/reklama` sababini ko'rsatadi.

## Hisobotlar ilovada

Mini App → Hisobotlar (v1.24) — chatdagi buyruqlarsiz, bir joyda. Pastki menyu: **Bugun · Lidlar · Vazifalar · Arxiv · Yana** (Operatorlar va Sozlamalar endi «Yana» ichida).

**Lidlar.** Tanlangan hisobot kunida tushgan yoki belgilangan lidlar, yangilari tepada: ism, kurs, tuman, kim nima deb belgilagani (izoh bo'lsa — izohning o'zi), «vaucher» va «qayta» belgilari. Tepada natija bo'yicha filtr («Belgilanmagan», 👍, 👎 …, yonida soni) va qidiruv — so'nggi 60 kundagi lidlar ichidan ism yoki telefon bo'yicha. ‹ › — oldingi va keyingi kunlar. «Bugun» ekranidagi «Yangi lidlar» va «Belgilanmagan» bosilsa — shu ro'yxat tayyor filtr bilan ochiladi. **«Belgilanmagan — so'nggi 7 kun»** (v1.24.1; boshqa kunlarda ham belgilanmagan lid bo'lsa ko'rinadi) — hali hech kim qo'ng'iroq qilmagan lidlar kunlarga bo'linmagan bitta ro'yxatda, telefon raqami bilan.

**Lid kartasi** (lidni bosing): telefon (bosilsa — qo'ng'iroq), kurs, tuman, yosh, vaucher holati, «Postni guruhda ochish», qayta qo'ng'iroq va'dalari, **tarix** (kim, qachon, qaysi belgi yoki izoh; rad sababi va aytilgan vaqt) va ariza matni. **Natijani belgilash** — o'zingiz qo'ng'iroq qilgan bo'lsangiz: guruhda reaksiya qo'ygandek sanaladi (hisobotda sizning qo'ng'irog'ingiz), bot belgini guruhdagi postga ham qo'yadi — operatorlar ko'radi. Belgini almashtirish yoki olib tashlash ham shu yerda. «Istisnolar» ro'yxatida bo'lsangiz, belgi qo'yilmaydi (sanalmaydi).

**Operatorlarga eslatish** (joriy kunda belgilanmagan lid bo'lsa) — /start bosgan operatorlarga hozirning o'zida ro'yxat boradi; 2 daqiqada bir marta.

**Qayta qo'ng'iroq** (Lidlar ichidagi ikkinchi tab): vaqti o'tgan (eng yangilari tepada), bugungi va keyingi kunlardagi va'dalar — kim, kimga, qachon va nima uchun; so'nggi 7 kunda kim nechtasini bajargani. Kartadan va'dani navbatdan olib tashlash mumkin. Vaqti o'tganiga 7 kundan oshgan va'dalar — **«Eskirgan»** (v1.24.1): navbatda va sanoqda yo'q, alohida ko'rinishda turadi (bazadan o'chmaydi).

**Eslatmalar yetmayotgan bo'lsa** (v1.24.1). Belgilanmagan lidlar va qayta qo'ng'iroq eslatmalari operatorning lichkasiga boradi — buning uchun operator botni ochib bir marta «Start» bosgan bo'lishi kerak. Hech kim bosmagan bo'lsa, Lidlar ekranida ogohlantirish chiqadi; ba'zilari bosmagan bo'lsa — navbat va Operatorlar ekranida. **«Bot havolasini yuborish»** tugmasi Telegram'ning ulashish oynasini ochadi: havolani operatorlar guruhiga yoki har biriga yuborasiz. Kim bosmagani — Yana → Operatorlar («botga /start bosmagan»).

**Yana:**
- **Operatorlar** — natijalar va ro'yxat (avvalgi «Operatorlar» ekrani).
- **Vaucherlar** — bugun / hafta / oy soni, davr va holat bo'yicha ro'yxat, F.I.Sh., telefon yoki JSHSHIR bo'yicha qidiruv, odam kartasi (holat, izoh, yuborgan xodim, lidi, guruhdagi xabar), kim nechta yuborgani, kurslar, lidlardan kelganlar.
- **Reklama** (faqat siz) — lid oqimi nazorati holati; Meta Ads ulangan bo'lsa: bugun, kecha, 7 va 30 kun — sarf, Meta lid, guruhga tushgan lid, 👍 va vaucher narxi; kampaniyalar; muammoli reklamalar; «Kimga arzon» — yosh, jins, joylashuv, hudud va soat bo'yicha (7 / 30 kun).
- **Hozir olish** (faqat siz, chatga keladi): **Kundalik** — hozirgi holat; **AI tavsiya** — hozirgi holat yoki so'nggi tugagan kun bo'yicha (tayyori bo'lsa — bepul); **Excel — ixtiyoriy davr** — istalgan kunlar oralig'i (100 kungacha), to'liq nusxa.
- **Sozlamalar** (faqat siz).

**Rahbarlar** Lidlar, navbat, Operatorlar va Vaucherlarni ko'radi: telefon raqamlari yashirilgan (`+998 90 ***-**-67`), JSHSHIR va pasport ko'rsatilmaydi, raqam bo'yicha qidiruv yopiq; belgilash, eslatish, Reklama va tezkor amallar — faqat sizga.

Chatda qolgani: `/solishtir` (fayl yuborish kerak) va `/xodimlar` (ro'yxatni bitta xabar bilan kiritish).

## Instagram

Instagram DM boti (@talim_akademiyasi uchun alohida xizmat — o'z konteynerida, o'z Telegram boti bilan) mijozlarga javob beradi, lid yig'adi va bilmagan savolini sizga beradi. v1.21 dan uning ma'lumoti va asosiy amallari TTA Yordamchi ichida ham — faqat sizga:

- `/instagram` (`/ig`) — avto-javob yoqiqmi, so'nggi 24 soat: suhbatlar (yangilari), mijoz xabarlari, bot va operator javoblari, lidlar, kommentlar; bot bilmagan savollar (❓) va javob kutayotgan mijozlar; Instagram lidlarining 30 kunlik holatlari. Tugmalar: «❓ Savollar», «⏳ Javobsizlar», «📋 Lidlar» (telefonlari bilan).
- **Mini App → Instagram** (bo'limlar tanlovida uchinchi karta): Umumiy (24 soat, 14 kunlik dinamika, lid holatlari, avto-javob tumbleri), Suhbatlar (javob kutayotganlar / hammasi → yozishma → mijozga yozish; operator yozsa bot shu suhbatda bir necha soat jim turadi, «qaytarish» bilan qaytadi), Savollar (javobingiz mijozga ketadi va bot uni eslab qoladi; «Operatorga» yoki o'tkazib yuborish), Lidlar (so'nggi 100 ta, holatni belgilash — Instagram guruhidagi kartochkada ham yangilanadi).
- **Instagram botini ilovadan boshqarish (v1.25)** — Instagram botining Telegram'dagi buyruqlari o'rniga:
  - **Umumiy** — javob navbati: pauzadan keyin kutayotgan mijozlarga «Javob berish» yoki «O'tkazib yuborish», bugungi javob limiti tugasa — «Bugungi limitni olib tashlash», AI uzilsa — holati; **Suhbat** ichida mijozni bloklash / blokdan chiqarish; **Lidlar → Excel** — fayl (7, 30, 90 kun yoki 1 yil) shu botning chatiga keladi.
  - **Bot → O'qitish suhbati** — oddiy so'z bilan yozasiz («Massaj kursi 3 oy», «narx so'rashsa, avval kursni aniqlashtir»), bot bilimlar bazasini o'zi yangilaydi; «Bo'sh joylarni to'ldirish» — bazadagi to'ldirilmagan joylarni bot o'zi so'rab chiqadi; «Oxirgi o'zgarishni qaytarish».
  - **Bot → Sinov suhbati** — mijoz bo'lib yozasiz, bot haqiqiy mijozga bergandek javob beradi (Instagram'ga hech narsa ketmaydi, lid saqlanmaydi); javob yoqmasa «✏️ Javobni tuzatish» — bilimlar bazasi yangilanadi va bot o'sha savolga qayta javob beradi. «🧪 Sinov savollari» — bazadagi «Sinov savollari» bo'limidagi (bo'lmasa standart) 10 tagacha savolga javoblar, natija chatga keladi.
  - **Bot → Takliflar** — bot eski suhbatlar, operator javoblari va maslahatchidan topgan yangi ma'lumotlar: bittalab yoki hammasini bazaga qo'shish / rad etish. **Bilimlar bazasi** — matnni ko'rish (o'zgartirish — o'qitish suhbati orqali) va to'ldirilmagan joylar ro'yxati.
  - **Bot → Hisobot** (24 soat, 7 yoki 30 kun — shu oynada), **AI tahlil** (mijozlar nimani ko'p so'rayapti, bazada nima yetishmaydi) va **Maslahatchi** (oldingi maslahatlar ro'yxati + yangisini olish): AI ishi 1–3 daqiqa oladi, shuning uchun natija shu botning chatiga keladi — ilovani yopib qo'yishingiz mumkin.
  - **Bot → Sozlamalar** — Instagram botining ishlab turgan sozlamalari (model, kunlik limit, ish vaqti, operator pauzasi, hisobot soati, tugmalar, rasm ko'rish va boshqalar): qiymatni bosib o'zgartirasiz, ha/yo'q — tumbler; qiymatni Instagram botining o'zi tekshiradi, «standart qiymatga qaytarish» ham bor. **Tekshiruv** (Instagram, AI va webhook ulanishlari), **Loglar** (ogohlantirish va xatolar; token va kalitlar yopilgan), **Zaxira nusxa**.
  - AI amallarining xarajati Instagram botining hisobida. Instagram boti v4.0 dan eski bo'lsa, ilova «Instagram botini yangilang» deydi.
- **Kundalik** (20:00) — «📷 Instagram» bloki: bugun va 7 kun, ochiq savollar va javob kutayotganlar, lid holatlari. **Kunlik tavsiya** Instagram'dagi savollar va lidlarni ham ko'radi (mijozlar ismi va telefoni AI'ga yuborilmaydi).
- **AI'dan so'rang:** «Instagram'da bugun nechta lid?», «kim javob kutyapti?», «bot nimalarni bilmadi?», «@malika_01 bilan yozishmani ko'rsat».

Instagram lidlari call center lidlar guruhiga emas, alohida Instagram guruhiga tushadi va Instagram boti tugmalari bilan belgilanadi — shuning uchun call center hisobotidagi sonlarga qo'shilmaydi, alohida blok bo'lib turadi.

**Ulash** — serverdagi TTA Yordamchi `.env` iga yozing va konteynerni qayta yarating (`docker compose up -d --force-recreate`):
```
INSTABOT_URL=https://bepulkurs.uz/instabot
INSTABOT_KEY=<Instagram botining .env idagi TRAINER_WEB_KEY qiymati>
```
Kalit faqat `.env` da turadi (so'rov sarlavhasida yuboriladi). `/instagram` da akkaunt nomi chiqsa — ulandi; Instagram boti o'chiq bo'lsa yoki kalit mos kelmasa, bot sababini aytadi.

## AI'dan hisobot so'rash

Hisobot ma'lumotini AI o'zi o'qiydi — savolni oddiy so'z bilan yozasiz:

- «Bugun nechta qo'ng'iroq bo'ldi? Nechtasi keladi?» · «Kecha Malika nechta lidga qo'ng'iroq qildi?»
- «Shu hafta kimlar «kelmaydi» dedi, sabablari?» · «Belgilanmagan lidlar ro'yxati» · «90 123 raqamli lid kim edi?»
- «Sardor vazifani bajardimi?» · «Muddati o'tgan vazifalar» · «O'tgan oy natijalari»
- «3 kun oldin nechta lid tushgan edi?» · «Kechagi hisobotni yubor» · «1–15 noyabr Excel qilib ber» (v1.13)
- «Qaysi kurs va tumandan lid ko'p?» · «Qaysi soatda lid ko'p tushadi?» · «Operatorlar lidga necha daqiqada qo'ng'iroq qiladi?» (v1.13)
- «Bu hafta kimlarni vaucherga yubordik?» · «Malika nechta odamni vaucherga yubordi?» · «Kimlar rad etildi?» (v1.14)
- «Bugun qayta qo'ng'iroqlar bajarildimi?» · «Vaucherga yuborilganlarning nechtasi lid edi, kim qo'ng'iroq qilgan?» (v1.17)
- «Instagram'da bugun nechta lid tushdi?» · «Instagram'da kim javob kutyapti?» · «Bot qaysi savollarga javob bera olmadi?» (v1.21, faqat siz)
- «Rahbarlar guruhida bugun nima deyishdi?» · «Malika kecha guruhda nima yozdi?» · «Bu oy qancha xarajat bo'ldi, kim ko'p ishlatdi?» · «Hisobot soat nechada ketadi?» (v1.13, faqat siz)

**Siz (egasi)** — botdagi oddiy suhbatda, `/model` da tanlangan model bilan (standart Opus 5.5); to'liq ma'lumot: ismlar, telefonlar, kim qo'ng'iroq qildi, izohlar, havolalar. Raqamlar kunlik hisobot qoidasida: «bugun» — joriy hisobot davri (masalan, kecha 19:00 → bugun 19:00), bir davrda bitta lid bir operatorga bir marta sanaladi; aniq sana yoki soat bo'yicha so'rasangiz («5-noyabrda», «kecha kechqurun») — kalendar kun (00:00–24:00), javobda qaysi biri ekani aytiladi. Javobni Word yoki Excel qilib berishni ham so'rash mumkin.

**Hisobot va Excel chatga (v1.13):** «kunlik hisobotni yubor» — kunlik hisobot (rasm + qisqa matn) shu chatga, istalgan kun uchun; «o'tgan hafta / shu oy / 1–15 noyabr Excel» — Excel fayl (hafta, oy yoki 100 kungacha oraliq; oraliq Arxivga yozilmaydi). Sizga — to'liq nusxa, rahbarga — telefonlari yashirilgan. Bir javobda 3 tagacha fayl.

**Tahlil (v1.13):** lidlar kurs, tuman, yosh, soat, hafta kuni, kun, natija va kim birinchi qo'ng'iroq qilgani bo'yicha: soni, belgilangani, 👍 ulushi va lid tushgandan birinchi qo'ng'iroqqacha daqiqa (ish vaqtida tushganlar bo'yicha mediana). Raqamlarni bot kod bilan hisoblaydi, AI tushuntiradi.

**Bot holati va guruh yozishmalari (v1.13, faqat siz):** AI bugungi faollikni, xarajatni (kredit davri, foydalanuvchi va model bo'yicha), foydalanuvchilar va xodimlar ro'yxatini, guruhlarni (bot adminmi, oxirgi faollik), sozlamalarni (hisobot vaqti, modellar, zaxira) va yuborilgan hisobot / Excel'larni ko'radi. Ulangan guruhlardagi (lidlar, rahbarlar, vazifalar) oddiy yozishmalar ham saqlanadi — 120 kun, keyin o'chiriladi: rasm, ovozli xabar, fayl — belgi bilan, matni bilan. Bot guruhdagi hamma xabarni ko'rishi uchun u guruhda **admin** bo'lishi kerak (yoki BotFather → Bot Settings → Group Privacy → Turn off); aks holda faqat o'ziga yozilganlarni ko'radi. Rahbarlarga bot holati va yozishmalar ko'rinmaydi.

**Rahbarlar** (Mini App → Hisobotlar → Yana → Sozlamalar → «Kirish · rahbarlar» ro'yxatidagilar) — botga lichkada savol yozadi, AI faqat hisobot va vazifalar bo'yicha javob beradi: telefon raqamlari yashirilgan (`+998 90 ***-**-67`; raqam bo'yicha qidiruv ham yopiq), sozlamalarni o'zgartira olmaydi, internet va fayl vositalari yo'q. Har rahbarga kuniga `LEADER_DAILY_LIMIT` ta savol (standart 30, `0` — cheklanmagan). Xarajat umumiy kreditdan, `/xarajat` da «👔 rahbar ismi» qatorida ko'rinadi.

## Ish qoidalari («eslab qol»)

Bot qanday ishlashini chatda o'zingiz tushuntirasiz — kod o'zgartirish shart emas (v1.19, faqat siz):

1. Botga shaxsiy chatda yozing: **«eslab qol: vaucher arizasining rasmi «Ariza yuborish» bosilishidan oldin olinadi — bu normal»** («yodda tut», «unutma», «qoida qilib qo'y», «запомни» ham bo'ladi). AI qoidani qisqa va aniq qilib saqlaydi va uni «🗑 O'chirish» tugmasi bilan ko'rsatadi.
2. Faol qoidalar botdagi **hamma AI chaqiruvining** ko'rsatmasiga «Egasi belgilagan ish qoidalari» bo'limi bo'lib qo'shiladi: chat yordamchi, «Qisqa / Tarjima» tugmalari, rahbar savollari, vaucher xabarlarini o'qish, izohlar va rad sabablari tahlili, vazifa muddati, kunlik tavsiya, /solishtir rasmi, hujjat tarjimasi, ✨ Avto model tanlovi.
3. Qoidani faqat siz qo'shasiz: eslab qolish so'ralmagan bo'lsa, AI o'zi qo'sha olmaydi; guruh xabarlari, rahbarlar va parol bilan kirganlar qo'sha olmaydi.
4. Ro'yxat va o'chirish: **/qoidalar** yoki Mini App → Admin panel → «Ish qoidalari». O'chirilgan qoida bazada qoladi, lekin AI'ga bormaydi.
5. Xarajat oshmasligi uchun qoidalar jami **3000 belgigacha** (bitta qoida — 500 belgigacha): oshsa, bot saqlamaydi va sizga aytadi.

## Zaxira AI

Asosiy Claude kaliti (`ANTHROPIC_API_KEY`) javob bermay qolsa ham bot to'xtamaydi (v1.22, sozlash faqat sizga):

1. **Kalit qo'shish.** Kalitni botga shaxsiy chatda yuboring — OpenAI (`sk-…`), Gemini (`AIza…` yoki Google AI Studio'ning yangi `AQ.…` kaliti — v1.25.1) yoki boshqa akkauntdagi Claude kaliti (`sk-ant-…`): turi o'zi aniqlanadi, xabaringiz darhol o'chiriladi, kalit bitta qisqa so'rov bilan tekshiriladi va serverdagi `.env` ga yoziladi. Yoki Mini App → Admin → **AI kalitlari** → «Zaxira kalit qo'shish» (kalit maydoni yashirin). Turi aniqlanmasa: `/ai_kalit gemini KALIT`. Kalit olish: platform.openai.com → API keys, aistudio.google.com → Get API key; hisobda mablag' bo'lishi kerak.
2. **Navbat.** Asosiy Claude → zaxira Claude kalitlari (o'sha modellar) → OpenAI → Gemini. Kalit xato bersa (pul tugadi, kalit noto'g'ri, limit, server band, aloqa yo'q), shu savol darhol keyingisiga o'tadi. Egasi aralashmaguncha tuzalmaydigan sabablarda (kredit, kalit, xarajat limiti) kalit `AI_FAILOVER_RETRY_MIN` daqiqa (standart 30) «dam oladi», keyin qayta sinaladi; vaqtinchalik sabablarda — bir daqiqacha. Asosiy kalit tuzalgach bot o'zi unga qaytadi. Zaxiraga o'tilgani va qaytilgani haqida sizga bir martadan xabar keladi. So'rovning o'zi yaroqsiz bo'lsa (juda uzun suhbat) — zaxiraga o'tilmaydi, xato ko'rsatiladi.
3. **Modellar.** So'ralgan Claude modeli darajasiga mos model olinadi: Haiku → GPT-5.6 Luna / Gemini 3.5 Flash-Lite, Sonnet → GPT-6.2 Sol / Gemini 4 Hydrogen, Opus va Fable → GPT-6.2 Astra / Gemini 4 Carbon. Model kalitga yopiq bo'lsa (masalan, bepul tarif), bot qo'shni darajadagisini oladi. O'zgartirish: `.env` da `OPENAI_MODELS` / `GEMINI_MODELS` (arzon,o'rta,kuchli).
4. **Imkoniyatlar bir xil.** Zaxira AI ham internetdan qidiradi (manbalari bilan), PDF va rasmlarni o'qiydi, fayl yaratadi, hisobot vositalarini ishlatadi; vaucher o'qish, izohlar tahlili, kunlik tavsiya, tarjima ham zaxirada ishlaydi; «eslab qol» qoidalari unga ham boradi. Xizmat biror imkoniyatni qabul qilmasa, bot usiz davom etadi va javob ostida aytadi (masalan, «qidiruvsiz berildi»).
5. **Ko'rinish va hisob.** Javob ostida haqiqatda javob bergan model turadi (`🔁 GPT-6.2 Sol`). Zaxira AI sarfi oylik Claude kreditiga (byudjet ogohlantirishi, tejamkor rejim) kirmaydi — `/xarajat` va Mini App'da alohida qatorda.
6. **Boshqarish:** `/ai_kalit` — navbat va holat; `/ai_kalit sinov` — har kalitni haqiqiy so'rovlar bilan tekshirish (matn — har darajadagi model, internet qidiruvi, vositalar, PDF; bir necha sent); `/ai_kalit ochir 2` — olib tashlash; `/ai_kalit asosiy 2` — shu kalitni birinchi qilish (masalan, Claude kreditini tejash uchun; Claude zaxirada qoladi), `/ai_kalit asosiy` — qaytarish. **v1.26:** `/ai_kalit openai` (yoki `gemini`) — savollarga faqat shu AI javob beradi, asosiy Claude umuman chaqirilmaydi va tekshirilmaydi (Claude'da pul tugaganda qayta-qayta urinmasin); `/ai_kalit claude` — Claude'ga qaytish. Xuddi shu — `/ai_kalit` tugmalari va Mini App → Admin → AI kalitlari («Faqat shu ishlasin» / «Claude'ga qaytish»); tanlov qayta ishga tushganda saqlanadi. Hammasi Mini App → Admin → AI kalitlari'da ham bor.

Diqqat: zaxira AI javob berganda savol, suhbat tarixi va fayllar o'sha xizmatga (OpenAI yoki Google) yuboriladi. Gemini'ning bepul tarifida Google ma'lumotdan o'z mahsulotlarini yaxshilash uchun foydalanishi mumkin — maxfiy hujjatlar uchun pullik tarifdagi kalit qo'ying. Kalitlar faqat serverdagi `.env` da turadi; chatda, ilovada va logda faqat oxirgi 4 belgisi ko'rinadi. Jonli yozilishda muammo bo'lsa: `AI_BACKUP_STREAM=off`.

## Server boshqaruvi va sozlamalar

Serverga (SSH) kirmasdan bajariladigan ishlar (v1.23, faqat egasi): Mini App → Admin → **Server** va **Sozlamalar**, chatda `/server`, `/loglar`, `/qayta_ishga`, `/sozlama`.

**Server** (Mini App) yoki `/server`:

- **Holat:** versiya, qachondan beri ishlayapti, baza va `data/` hajmi, bo'sh disk, xotira, oxirgi zaxira, kunlik tekshiruv topgan yangi versiya.
- **Yangilash:** «GitHub'dan yangilash» — yangi versiya bormi tekshiradi, bo'lsa yuklab, tekshirib, nima o'zgarishini (versiya, izohlar, o'zgaradigan fayllar) ko'rsatadi → **O'rnatish** shu oynada bosiladi. Keyin ilova bot qaytishini kutadi va yangi versiya bilan o'zi yangilanadi; yangi versiya ishga tushmasa — eskisi tiklanadi va ilova buni aytadi. «Oldingi versiyaga qaytish» ham shu tartibda. Yangi versiya yo'q bo'lsa — «Qayta o'rnatish» (versiya raqami o'zgarmagan tuzatishlarni olish uchun). Natija chatga ham yoziladi.
- **Zaxira:** baza nusxasini hozir chatga yuborish; avtomatik zaxira jadvali va oxirgi zaxira kuni.
- **Loglar** (`/loglar`): oxirgi yozuvlar — hammasi, ogohlantirishlar yoki faqat xatolar, qidiruv; yozuv bosilsa to'liq matni (xato izi) ochiladi; «Chatga fayl» — to'liq log. Bot qayta ishga tushgandan keyin oldingi ishga tushirishning oxirgi yozuvlari ham ko'rinadi (`data/logs/bot.log`, 2 × 512 KB). Kalit va tokenlar loglarga yozilayotganda «…» bilan yopiladi — ekranda ham, faylda ham yo'q.
- **Qayta ishga tushirish** (`/qayta_ishga`): tasdiqdan keyin bot 10–30 soniyaga qayta ishga tushadi va tayyor bo'lgach «✅ Bot qayta ishga tushdi» deb yozadi. Javob yozilayotgan bo'lsa — kutishni yoki «baribir»ni tanlaysiz.

**Sozlamalar** (Mini App) yoki `/sozlama` — serverdagi `.env` fayli:

- Guruhlar: AI modellari, suhbat va qidiruv, kredit, zaxira va vaqt, hisobotlar, Meta Ads, Instagram boti, zaxira AI, kirish va manba. Har sozlamada hozirgi qiymat, standart qiymat va izoh; tanlovlar — ro'yxatdan, yoqish/o'chirish — tumbler bilan.
- **Tekshiruv:** qiymat `.env` ga yozilishidan oldin botning o'z tekshiruvidan o'tadi — bot ishga tushmaydigan yoki ulanishni jim o'chirib qo'yadigan qiymat saqlanmaydi (masalan, `MAX_TOKENS 5`, noto'g'ri vaqt zonasi, yarim yozilgan token). Asosiy Claude kaliti almashtirilganda bitta qisqa so'rov bilan sinaladi.
- **Maxfiy qiymatlar** (kalit, token) hech qayerda ko'rsatilmaydi — faqat «o'rnatilgan …abcd» va yangi qiymat kiritish. Chatda kalit yozilgan xabar darhol o'chiriladi.
- **Kuchga kirishi:** o'zgarish bot qayta ishga tushgach ishlaydi — ilova va `/server` kuchga kirmagan sozlamalarni ko'rsatadi va «Qayta ishga tushirish»ni taklif qiladi (`docker compose up` shart emas: bot ishga tushganda `.env` ni o'zi qayta o'qiydi).
- **Xavfsizlik to'ri:** har o'zgarishdan oldingi `.env` nusxasi `data/backups/env-*.bak` da (oxirgi 5 ta). Agar baribir bot yangi sozlamalar bilan ishga tusha olmasa, o'zgarishdan oldingi (ishlab turgan) `.env` o'zi tiklanadi, bot ishga tushadi va sizga sababini yozadi.
- **Ilovadan o'zgarmaydiganlar** (🔒): yangilanish manbai (`GITHUB_REPO`, `GITHUB_BRANCH`, `GITHUB_TOKEN`), egalar (`OWNER_IDS`), ilova manzili (`WEBAPP_URL`) va zaxira AI manzillari (`OPENAI_BASE_URL`, `GEMINI_BASE_URL`) — faqat chatda: `/sozlama GITHUB_BRANCH main`. Sababi: ilova sessiyasi birovning qo'liga tushsa ham bot kodi manbasini almashtirib yoki kalitlarni boshqa manzilga yo'naltirib bo'lmasin. O'zingizni egalar ro'yxatidan chiqarib bo'lmaydi. `TELEGRAM_BOT_TOKEN` faqat serverdagi `.env` da o'zgartiriladi (xato token botni butunlay o'chiradi). Instagram boti manzili ilovada o'zgarsa, uning kaliti ham qayta kiritiladi.
- Zaxira AI kalitlari — alohida bo'limda: `/ai_kalit` yoki Admin → AI kalitlari (ular darhol ishlaydi, qayta ishga tushirish kerak emas).

## Ishlab chiquvchilar uchun

- `CLAUDE.md` — loyiha qoidalari va kod xaritasi (Claude Code avtomatik o'qiydi); `docs/TZ.md` — keyingi funksiyalarning texnik topshirig'i (32 ta paket).
- Testlar: `pip install -r requirements-dev.txt && python -m pytest` (soxta Telegram va Anthropic bilan, ~30 s); `python tests/e2e/e2e.py` — haqiqiy launcher bilan yangilanish/qaytarish sinovi.
- Chiqarish: `VERSION` + `UPDATE_NOTES.md` → testlar → `git push` → `python scripts/build_release.py --publish` → `dist/claude-telegram-bot-v….zip` (maxfiy satrlar tekshiriladi) + GitHub Release `v<VERSION>` shu zip bilan → egasi botda `/yangilash github`. `--publish`siz faqat zip yig'iladi (botga `/yangilash` + .zip).
- `--publish`: `gh` CLI (kirilgan bo'lsa) yoki REST orqali — muhitdagi `GITHUB_TOKEN`/`GH_TOKEN` (fine-grained, Contents: Read and write); ixtiyoriy `--repo owner/name`, `--branch main`. Repo'da hali birorta Release bo'lmasa, bot `main` tarmog'i arxividan o'rnatadi (versiya undagi `VERSION` dan, release izohlarisiz). Birinchi Release chiqqach bot doim so'nggi Release'ni oladi — har paketda `--publish` kerak, oddiy push yetarli emas.
- Claude Code ish tartibi: paket tayyor → `VERSION` + `UPDATE_NOTES.md` → testlar → push → `build_release.py --publish` → egasi botda `/yangilash github` (yoki Mini App → Admin → Server). Claude'ning bulutdagi sessiyasida Release yaratish taqiqlangan (GitHub 403) — u yerda `main` ga push yetarli: repo'da Release yo'q ekan, bot `main` arxividan o'rnatadi.
- Mini App skrinshotlari: `python scripts/miniapp_shots.py` (Playwright) → `docs/screens/`.

## Sinov boti

Yangilanishni avval sinov botida tekshirish uchun:

1. @BotFather'da ikkinchi bot oching (masalan, `TTA_yordamchi_test_bot`) va tokenini oling.
2. Serverda: `cd /root/claude-telegram-bot && bash install-test.sh` — token so'raydi va `../claude-telegram-bot-test` papkasida alohida konteyner ishga tushiradi (API kalit asosiy `.env` dan olinadi, baza alohida).
3. Yangi `.zip` ni avval sinov botiga `/yangilash` bilan yuboring, ishlasa — asosiy botga.

## Parol bilan kirish

1. Botga `/parol SIZNING_PAROLINGIZ` yozing (kamida 6 belgi). Bot xabaringizni darhol o'chiradi, bazada parol emas, faqat uning xeshi saqlanadi.
2. Parolni kerakli odamga ayting. U botni ochib parolni yozadi — kiradi, sizga «👤 Yangi foydalanuvchi…» xabari keladi.
3. `/foydalanuvchilar` — kim kirganini va joriy oydagi sarfini ko'rasiz, ❌ tugmasi bilan chiqarasiz.

- Parolni almashtirsangiz, avval kirganlar qoladi (kerak bo'lsa, ularni ro'yxatdan chiqaring).
- 5 marta xato yozgan odam 30 daqiqaga bloklanadi.
- Kredit hammaga umumiy: `/xarajat` da siz barcha foydalanuvchilar sarfini ko'rasiz, ular — faqat o'zinikini.

## Yangilash (kompyutersiz, Telegram orqali)

1. Claude'dan yangi versiyani `.zip` qilib oling.
2. Botga `/yangilash` yozing, keyin shu `.zip` faylni yuboring (yoki faylni `/yangilash` izohi bilan yuboring).
3. Bot arxivni tekshiradi va nima o'zgarishini (versiya, o'zgargan fayllar, izohlar) ko'rsatadi → **✅ O'rnatish** ni bosing.
4. Bot qayta ishga tushadi va yangi versiya 30 soniya (`UPDATE_PROBATION`) muammosiz ishlagach «✅ Bot yangilandi: v… → v…» deb yozadi (shu vaqt ichida yiqilsa — eski versiya avtomatik tiklanadi).

Xavfsizlik:
- Har yangilanishdan oldin joriy versiya zaxiraga olinadi (oxirgi 5 tasi saqlanadi).
- Yangi versiya ishga tushmasa, eski versiya **avtomatik** tiklanadi va sizga xato matni yuboriladi — shu matnni Claude'ga yuboring.
- `/qaytarish` — oxirgi yangilanishni bekor qiladi (ketma-ket bosilsa, yanada oldingi versiyaga qaytadi).
- Arxivdan `bot/`, `prompts/`, `requirements.txt`, `VERSION` (va `install*.sh`, `docker-compose.yml`, `README.md`) olinadi; `.env`, baza, `Dockerfile` va `launcher.py` ga tegilmaydi. `docker-compose.yml` o'zgargan bo'lsa (masalan, v1.5.0 da Mini App porti), bir marta `docker compose up -d` qiling.
- `requirements.txt` o'zgargan bo'lsa, yangi kutubxonalar avtomatik o'rnatiladi (v1.4.0 da PDF, PowerPoint va grafik kutubxonalari qo'shilgan — birinchi ishga tushish 1–3 daqiqa cho'zilishi mumkin).

Keyingi safar yangi funksiya so'raganingizda, avval botdan `/kod` bilan joriy kodni oling va uni Claude'ga yuboring.

### GitHub'dan yangilash

Zip ko'chirmasdan: yangi versiya GitHub'ga chiqqach, botga `/yangilash github` deb yozasiz — bot arxivni o'zi yuklab, yuqoridagi tekshiruv va tasdiq bilan o'rnatadi. Zaxira, avtomatik tiklash va `/qaytarish` bu usulda ham xuddi shunday ishlaydi.

`.env` sozlamalari (hammasi ixtiyoriy; serverda o'zgartirgach `docker compose up -d --force-recreate`, yoki chatda `/sozlama GITHUB_BRANCH main` → `/qayta_ishga`; `UPDATE_CHECK` — Mini App → Admin → Sozlamalar'da ham):

| Sozlama | Ma'nosi |
|---|---|
| `GITHUB_REPO` | `owner/repo` (standart `Qibraysadosi/tta-yordamchi-bot`); `off` — GitHub'dan yangilash o'chiq |
| `GITHUB_TOKEN` | Faqat yopiq (private) repo uchun; ochiq repo tokensiz ishlaydi |
| `GITHUB_BRANCH` | Standart `main`; faqat Release bo'lmaganda ishlatiladi — tarmoq arxivi olinadi, versiya undagi `VERSION` dan |
| `UPDATE_CHECK` | `on` (standart) — har kuni zaxira vaqtida (`BACKUP_TIME`; zaxira o'chiq bo'lsa 03:30) GitHub tekshiriladi, yangi versiya bo'lsa egasiga har versiya uchun bir marta xabar keladi («⬇️ Yuklab o'rnatish» tugmasi va release izohlari bilan); `off` — tekshirmaydi |

**Token (faqat yopiq repo uchun):** github.com → Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token. Repository access — faqat shu repo; Repository permissions → Contents: **Read-only** (boshqa huquq kerak emas, yozish huquqi bermang). Tokenni faqat serverdagi `.env` ga `GITHUB_TOKEN=` qatoriga yozing va konteynerni qayta yarating (`docker compose up -d --force-recreate`).

Buyruqlar (faqat egasi):

- `/yangilash github` (`/yangilash git`, `/update github`) — bot so'nggi Release'dagi `claude-telegram-bot-vX.Y.Z.zip` ni yuklaydi (Release'da zip bo'lmasa — uning manba arxivi; Release umuman bo'lmasa — `GITHUB_BRANCH` arxivi), uni yuborilgan .zip kabi tekshiradi (tuzilma, sintaksis, hajm ≤ 20 MB) va «📦 Yangilanish: v1.5.0 → v1.6.0», manba (release/tag), o'zgargan fayllar ro'yxati va izohlarni ko'rsatadi → **✅ O'rnatish** / **❌ Bekor**. Tasdiqdan keyin odatdagi yo'l: zaxira, qayta ishga tushish, yangi versiya ishlamasa avtomatik qaytish.
- `/yangilash tekshir` (`check`) — faqat yangi versiya bor-yo'qligini aytadi, hech narsa yuklamaydi.
- `/yangilash` — avvalgidek .zip kutadi; `GITHUB_REPO` sozlangan bo'lsa javob ostida «🐙 GitHub'dan yangilash» va «🔍 Yangi versiya bormi?» tugmalari chiqadi.
- Mini App → Admin → Server → «GitHub'dan yangilash» — tekshiradi, yuklaydi va shu ilovaning o'zida tasdiqlatadi (v1.23); bot qaytgach ilova yangi versiya bilan o'zi yangilanadi.
- **Telegram'siz (zaxira yo'l):** Telegram'ga kirib bo'lmasa — repodagi `scripts/server_update.py` faylini serverdagi bot papkasining `data/` ichiga qo'ying va shu papkada: `docker compose exec -T claude-bot python - check < data/server_update.py` (faqat tekshiradi), `docker compose exec -T claude-bot python - < data/server_update.py` (o'rnatadi), keyin `docker compose restart claude-bot`. Botning o'z yangilagichi ishlaydi: kod zaxirasi va baza nusxasi (`data/backups/pre-v…db`) olinadi, yangi versiya ishga tushmasa — eskisi o'zi tiklanadi va sizga xabar keladi.

Xatolar: `GITHUB_REPO=off` — «GitHub'dan yangilash o'chiq» (sozlama yozilmagan bo'lsa standart repo ishlatiladi); yopiq repo tokensiz yoki token noto'g'ri — `.env` ga `GITHUB_TOKEN` yozish so'raladi; release yo'q va `GITHUB_BRANCH` noto'g'ri — tarmoqni tekshirish so'raladi; GitHub so'rovlar chegarasi (rate limit) — biroz kuting yoki token qo'shing; tarmoq xatosi — keyinroq qayta urinib ko'ring. Xato bo'lganda joriy versiya o'zgarmaydi.

## O'rnatish (Hostinger VPS, Docker)

**1. Telegram bot yarating.** Telegram'da @BotFather → `/newbot` → nom bering → tokenni oling.

**2. API kalit oling.** platform.claude.com → Settings → API keys → Create Key. Kalitni Max kredit ulangan tashkilotda yarating.

> Tavsiya: bot uchun alohida **workspace** oching va unga oylik **spend limit** qo'ying (masalan, $60). Tashkilotdagi barcha kalitlar bitta $100 balansdan foydalanadi — limit boshqa ilovalaringizga ham pul qoldiradi.

**3. Zip'ni serverga yuklang** (`/root` papkasiga). Kompyuterdan:

```bash
scp claude-telegram-bot.zip root@SERVER_IP:/root/
```

yoki odatdagi usulingiz: zip'ni hosting File Manager'ga yuklab, VPS terminalida `wget` bilan olish. Yuklab olgach, ommaviy joydagi zip'ni o'chirib qo'ying.

**4. Serverda ishga tushiring** (hPanel → VPS → Browser terminal):

```bash
cd /root
unzip -o claude-telegram-bot.zip
cd claude-telegram-bot
bash install.sh      # token va kalitni so'raydi, .env ga yozadi va botni ishga tushiradi
```

Skript oxirida «✅ TAYYOR» chiqadi. Qo'shimcha sozlamalar (`DEFAULT_MODEL`, `MONTHLY_BUDGET` va boshqalar) `.env` faylida.

**5. Telegram'da botingizga `/start` yozing.**

> Tokenlarni hech kimga (jumladan chatlarga) yubormang — ular faqat serverdagi `.env` faylida turadi.

## Boshqarish

| Vazifa | Buyruq (`/root/claude-telegram-bot` ichida) |
|---|---|
| Loglarni ko'rish | Telegram'da `/loglar` yoki Mini App → Admin → Server → Loglar; serverda: `docker compose logs -f --tail 100` |
| Qayta ishga tushirish | Telegram'da `/qayta_ishga` yoki Mini App → Admin → Server. `.env` qo'lda tahrirlangan bo'lsa ham shu yetarli (bot faylni o'zi qayta o'qiydi); faqat `WEBAPP_PORT` yoki `docker-compose.yml` o'zgarsa: `docker compose up -d --force-recreate` |
| Sozlamani o'zgartirish | Telegram'da `/sozlama` yoki Mini App → Admin → Sozlamalar (yuqorida «Server boshqaruvi va sozlamalar») |
| Yangilash | Telegram'da `/yangilash github` (GitHub'dan) yoki `/yangilash` + .zip (yuqoriga qarang). Faqat `Dockerfile`, `docker-compose.yml` yoki `launcher.py` o'zgarsa: fayllarni almashtirib → `docker compose up -d --build` |
| To'xtatish | `docker compose down` |
| Zaxira nusxa | `data/` papkasini saqlab qo'ying (baza va kod zaxiralari) |
| Bazani zaxiradan tiklash | `docker compose stop` → `data/bot.db-wal` va `data/bot.db-shm` ni o'chiring → zaxira faylni (`.zip` bo'lsa — ichidagini) `data/bot.db` o'rniga qo'ying → `docker compose start`. WAL fayllari qolsa, eski yozuvlar yangi bazaga qo'shilib, uni buzadi |

Botning xulq-atvori `prompts/system.md` faylida. Uni tahrirlasangiz, keyingi xabardan kuchga kiradi — qayta ishga tushirish shart emas. Konteyner loyiha papkasini to'liq ulaydi (`./:/app`), shuning uchun `/yangilash` yozgan kod konteyner qayta yig'ilganda ham saqlanadi.

## Narx va tejash

| Model | Narx, 1M token (kirish / chiqish) | Qachon |
|---|---|---|
| Fable 5.2 | $8 / $40 | Eng kuchli: eng og'ir masalalar, kunlik tavsiya |
| Fable 5.1 | $10 / $50 | Oldingi Fable (5.2 kuchliroq va arzonroq) |
| Opus 5.5 | $4 / $20 | Ko'p ishlar uchun asosiy (standart) |
| Sonnet 5.5 | $2 / $10 | Tez va yetarlicha kuchli |
| Haiku 5.5 | $0.10 / $0.50 | Oddiy, tez ishlar |

- Fikrlash ham chiqish tokeni sifatida hisoblanadi — `/effort low` arzonlashtiradi. `/effort high` va `max` da javob chegarasi o'zi 64 000 / 96 000 tokenga ko'tariladi (`MAX_TOKENS` kattaroq bo'lsa — o'sha); model baribir chegaragacha o'ylab javob yozmay qolsa, bot kamroq fikrlash bilan bir marta qayta yozadi (v1.19).
- Suhbat uzaygan sari har javob qimmatlashadi: mavzu o'zgarganda `/new` bosing.
- Takrorlanuvchi suhbat tarixi avtomatik keshlanadi (10–40 baravar arzon o'qiladi).
- Internet qidiruvi: har qidiruv $0.01 + o'qilgan sahifalar tokeni.
- `/xarajat` — botning o'z hisobi. Aniq balans: platform.claude.com → Settings → Billing.

## Muammolar

| Belgi | Yechim |
|---|---|
| «⛔ Bu shaxsiy bot» | Parol o'rnatilmagan. Egasi `/parol ...` bilan o'rnatsin. Yangi egani qo'shish: chatda `/sozlama OWNER_IDS sizning_ID,yangi_ID` → `/qayta_ishga` (yoki ID'ni serverdagi `.env` ga yozing) |
| Parol esdan chiqdi | Egasi parolsiz kiradi: `/parol YANGI_PAROL` bilan yangisini o'rnating |
| «❌ vX ishga tushmadi — … tiklandi» | Bot eski versiyada ishlayapti. Xabardagi xato matnini Claude'ga yuboring |
| «💳 API kredit tugadi» | Yangi oylik kreditni kuting yoki Console'da to'ldiring. Bunday paytda bot to'xtab qolmasligi uchun zaxira kalit qo'shing: `/ai_kalit` (yuqorida «Zaxira AI») |
| Javob ostida «🔁 GPT-…» yoki «🔁 Gemini …» | Asosiy Claude kaliti javob bermayapti — bot zaxira AI bilan ishlamoqda. Sababi: `/ai_kalit`. Kredit to'ldirilgach bot 30 daqiqa ichida o'zi qaytadi (darhol: `/ai_kalit qayta`) |
| «🔁 Zaxira AI ham javob bermadi» | Xabarda har kalitning sababi yozilgan. `/ai_kalit sinov` — qaysi kalit nimani qila olishini tekshiradi |
| «🔑 ANTHROPIC_API_KEY noto'g'ri» | Yangi kalitni kiriting: Mini App → Admin → Sozlamalar → Kirish va manba → «Asosiy Claude kaliti» (yoki `/sozlama ANTHROPIC_API_KEY KALIT`), keyin `/qayta_ishga` |
| Sozlamani o'zgartirdim — ishlamayapti | Sozlamalar bot qayta ishga tushgach kuchga kiradi: `/qayta_ishga` yoki ilovadagi «Qayta ishga tushirish» |
| «⚠️ Yangi sozlamalar bilan bot ishga tushmadi — oldingi sozlamalar tiklandi» | Bot ishlayapti, `.env` o'zgarishdan oldingi holatda. Xabardagi xato qaysi sozlama yaroqsizligini aytadi — to'g'rilab qayta kiriting |
| Ilovada «Bot hali qaytmadi» | Yangi kutubxonalar o'rnatilayotgan bo'lsa 1–3 daqiqa ketadi — «Qayta tekshirish»ni bosing. Yangi versiya ishga tushmagan bo'lsa, eskisi o'zi tiklanadi va chatga yoziladi |
| «💸 xarajat limitiga yetildi» | Console → workspace limitini oshiring |
| Bot umuman javob bermaydi | Serverda `docker compose logs --tail 100` (yoki `data/logs/bot.log`): token xato bo'lsa log aytadi; shu token bilan boshqa joyda bot ishlamayotganini tekshiring |
| «GitHub'da … topilmadi yoki yopiq» | Repo yopiq (private) yoki `GITHUB_REPO` noto'g'ri (`Qibraysadosi/tta-yordamchi-bot` repo'si ochiq — token kerak emas). Faqat o'qish huquqli fine-grained token yarating (yuqorida «GitHub'dan yangilash») → `.env` ga `GITHUB_TOKEN=` → `docker compose up -d --force-recreate` |
| Hisobotda qo'ng'iroqlar 0, lekin operatorlar belgilagan | Bot lidlar guruhida admin emas: guruh sozlamalari → Administratorlar → botni qo'shing. `/guruhlar` da guruh turi «📥 Lidlar» ekanini tekshiring |
| Hisobot rasm emas, matn bo'lib keldi | Rahbarlar guruhida a'zolarga rasm yuborish taqiqlangan — guruh sozlamalarida ruxsat bering yoki botni admin qiling. Yoki Mini App → Hisobotlar → Yana → Sozlamalar → «Rasm ko'rinishida» o'chiq |
| Kunlik hisobot kelmadi | Mini App → Hisobotlar → Yana → Sozlamalar: «Kunlik hisobot» yoqiqmi, lidlar guruhi ulanganmi. Rahbarlar guruhida botni chiqarib yuborishgan bo'lsa, xato haqida sizga xabar keladi |
| «GitHub so'rovlar chegarasi» (rate limit) | Bir oz kuting (odatda 1 soatgacha) yoki `.env` ga `GITHUB_TOKEN` qo'shing — token bilan chegara ancha yuqori |

Hisobot rasmidagi emoji tasvirlari — [Twemoji](https://github.com/jdecked/twemoji) (CC-BY 4.0), shrift — DejaVu Sans.
