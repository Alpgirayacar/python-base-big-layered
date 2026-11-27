# Spec 0002 — Ziyaretler Cloudflare'den, kalıcı günlük geçmiş, süzülmüş tıklamalar (mini)

- Status: Shipped
- Mode: lite
- Plan: bu dosyanın sonunda ("Plan")
- Source: sahip isteği (sohbet, 2026-11-27): bizesor'un ziyaret sayma kararlarını (bizesor commit
  `c523f55`, spec 0026; CSP betik bayrağı spec 0025) şablona taşı. Kendi sayacımız botlarla günde
  yüzlerce, binlerce sahte ziyaret gösteriyor.
- Design: panel görünümü mevcut bej düzen (`admin/app/static/admin.css`); yeni sayfa `/visits`.
- Supersedes: yok (şablonun önceki davranışı spec'siz: sitenin kendi sayfa sayacı)

## Intent
Ziyaret ve sayfa görüntüleme artık Cloudflare Web Analytics'ten gelir; sitenin kendi sayacı botlarla
şiştiği için kapanır. Cloudflare veriyi yaklaşık 184 gün tuttuğu için günlük sayıları backend'in
veritabanına kalıcı olarak yazılır. Tıklamaları site saymaya devam eder, ama süzerek. Karar
`docs/decisions/0002-ziyaretler-cloudflare.md`'de.

## Changed behavior
- [x] CB-1 — **Sitenin sayfa sayacı kapanır.** Site sayfa görüntüleme ve ziyaret bildirmez;
  `PageViewMiddleware` eklenmez. Kod ve testi kalır; nasıl geri açılacağı `site/app/__init__.py`'de
  yazılıdır. `site_events_daily`'deki eski sayfa satırları kalır, panelde gösterilmez.
- [x] CB-2 — **Tablo.** `cloudflare_daily_stats` (migration `0002`): `day` (Türkiye günü), `kind`
  (`total`, `pages`, `countries`, `sources`, `devices`), `key` (toplamda `*`), `page_views`, `visits`,
  `fetched_at`. `(day, kind, key)` benzersizdir; her türden o günün ilk 100 satırı saklanır. Kişisel
  veri yoktur.
- [x] CB-3 — **Arka plan görevi** (backend `lifespan`, `CloudflareHistoryTask`): açılıştan 2 dakika
  sonra, sonra 6 saatte bir; `threading.Event` ile durur. Ortam `test` ise ya da üç ayardan biri
  eksikse başlamaz. Her tur bizesor'daki gibidir (`docs/domain.md` BR-13): bugün yok; dün ve önceki
  gün her turda yeniden; 182 güne kadar eksik günler; yeniden eskiye, günler arasında 1 sn; `auth`
  hatası turu durdurur, `http`/`query` o günü atlar. Canlıdaki iki worker'dan yalnızca biri bir turu
  çalıştırır (PostgreSQL advisory lock).
- [x] CB-4 — **API ve Özet sayfası.** `GET /api/v1/analytics/cloudflare?days=` (editör ve üstü):
  `state` `off`/`ok`/`failed`, canlı ziyaret, sayfa görüntüleme, listeler (10 dk önbellek) ve aynı
  günlerin kayıtlı günlük sayıları. Panelin Özet'i 7/30/90 gün seçer ve şunları gösterir: "Kaynak:
  Cloudflare Web Analytics — bu sayılar sitenin kendi sayacından değil, Cloudflare'den alınmaktadır."
  notu ve alındığı an, ziyaret ve sayfa görüntüleme, kayıtlı günlerden günlük tablo, en çok okunan
  sayfalar, ülkeler, kaynaklar, cihazlar, sitenin kendi (süzülmüş) tıklamaları. Ayar yoksa ya da
  Cloudflare yanıt vermezse açık bir uyarı çıkar; sayı gösterilmez.
- [x] CB-5 — **Geçmiş.** `GET /api/v1/analytics/cloudflare/history?first=&last=` (editör ve üstü) ve
  panelde `/visits`: tarih aralığı formu (varsayılan dün dahil son 12 takvim ayı, en fazla 10 yıl,
  geçersizde not ile varsayılan), aralığın toplamı, kayıt durumu, aylık tablo, 93 güne kadar günlük
  tablo, listeler. Cloudflare'den gelen adlar kaçışlanır.
- [x] CB-6 — **Tıklama süzgeci** (`site/app/clicks.py`, bizesor'un `ClickFilter`'ı): ad izin
  listesinde, bot değil, sitenin kendi sayfasından (`Sec-Fetch-Site: same-origin`, yoksa `Origin`),
  iç ağ adresi değil, aynı adres grubu + tarayıcı + ad 2 sn içinde tekrar değil. Hem `/e` beacon'ı hem
  iletişim formunun `contact_sent` tıklaması bu süzgeçten geçer. Yanıt her durumda 204.
- [x] CB-7 — **CSP betik bayrağı** (`CLOUDFLARE_WEB_ANALYTICS_BEACON`, sitede
  `SITE_CLOUDFLARE_WEB_ANALYTICS_BEACON`): açıkken sitenin CSP'sine `script-src
  https://static.cloudflareinsights.com` ve `connect-src 'self' https://cloudflareinsights.com`
  eklenir; kapalıyken CSP aynen kalır.

## Preserved behavior
- [x] PB-1 — Token yokken backend, site, panel ve testler çalışır; görev başlamaz, test ortamında hiç
  başlamaz.
- [x] PB-2 — Tıklama toplama (`POST /analytics/events`, dakikalık gönderim, adres başına hız sınırı,
  izin listesi) ve `GET /analytics/summary` aynen çalışır.
- [x] PB-3 — İzin tablosu kapalı kalır: iki yeni uç tabloda (EDITOR); site anahtarı ve anonim çağıran
  bu uçlara giremez. Katman kuralları (`lint-imports`) üç uygulamada da geçerlidir; `httpx` backend'de
  yalnızca `app.integrations` içindedir.
- [x] PB-4 — Beacon bayrağı kapalıyken sitenin CSP'si değişmez; satır içi betik yoktur.
- [x] PB-5 — Makale okunma sayacı (`count_view`, BR-7) değişmez.

## Out of scope
- **Açık karar: makale okunma sayacı.** `count_view` (ziyaretçi özetiyle 24 saatte bir) de kendini
  bot diye tanıtmayan isteklerle şişer. Bu spec onu değiştirmez; ayrı bir karar gerekir (seçenekler:
  aynı tıklama süzgeci, Cloudflare'in sayfa listesini kullanmak ya da sayacı kaldırmak).
- Panele girmiş kullanıcının tıklamalarını süzmek: panel ayrı alan adında, oturum çerezi siteye
  gelmez; site bunu bilemez (bizesor tek uygulama olduğu için biliyor).
- Cloudflare'in 184 günden eski verisi: geri getirilemez.
- Grafik; ilk sürümde yalnızca tablolar.
- Şehir boyutu, yalnızca Cloudflare'den gelen trafiği kabul eden nginx kuralı.

## Bizesor'dan farklar (tek uygulama → üç uygulama)
| Konu | bizesor | Şablon |
|---|---|---|
| Panel sayıları nasıl alır | Servisi doğrudan çağırır | İki salt okunur API ucu; panel yalnızca API'yi okur |
| Özet'in günlük tablosu | Route'ta `HistoryRange(today-days, today-1)` | Serviste `recent(days)`, aynı aralık |
| Tarih aralığı denetimi | Panel route'u | Backend (`HistoryRange.resolve`); panel metni olduğu gibi iletir |
| Görev | Tek süreç | Her worker başlatır, advisory lock bir tura izin verir |
| Ayar kapısı | Token + hesap kimliği | Üç ayarın hepsi (bizesor'un belgelediği niyet) |
| Yönetici süzgeci | Oturum çereziyle | Yok (site bilemez) |
| Süzgeç belleği | Tek süreç | Site worker başına; iki worker'da 2 sn tekrar nadiren iki kez sayılabilir |
| CSP bayrağı | Yalnızca herkese açık sayfalar | Sitenin tamamı (sitede panel yok); panelin CSP'si değişmez |

## Definition of Done
- [x] `scripts/check` green
- [x] Independent review done (bizesor oturumu: diff ve `scripts/check` gözden geçirildi)
- [x] Criterion ↔ evidence table complete for CB-* **and** PB-*
- [ ] (projede, şablonda değil) Canlıda ilk turdan sonra yaklaşık 6 aylık veri var; günlük sayılar Cloudflare panelindekilerle
  aynı (elle kontrol, projeye göre)
- [x] Spec moved to `specs/done/` (immutable there)

## Plan
1. Backend: ayarlar, `integrations/cloudflare.py` (bizesor'dan aynen), model + migration `0002`,
   `CloudflareStatRepository`, `service/cloudflare.py` (planner, sync, okuma), registry ve container.
2. Backend: `CloudflareHistoryTask` (`main.py` lifespan, advisory lock), iki API ucu, şemalar,
   `Presenter`, `permissions.py` satırları.
3. Site: `PageViewMiddleware` eklenmez (not ile); `clicks.py` süzgeci beacon ve `contact_sent`'te;
   CSP bayrağı.
4. Panel: `BackendClient` metotları, Özet yeniden, `/visits` geçmiş sayfası, `_stats.html`.
5. Dağıtım: compose ve env örnekleri, `set_env.py --cloudflare`.
6. Testler (aşağıdaki tablo) ve belgeler (`domain.md`, `security.md`, `deployment.md`,
   `architecture.md`, ADR 0002).

## Proof
| Ölçüt | Kanıt |
|---|---|
| CB-1 | `site/tests/test_insights.py::test_the_site_no_longer_counts_page_views`, `::test_the_kept_page_view_middleware_still_counts_html_gets_not_bots`; `admin/tests/test_token_refresh.py::test_dashboard_shows_the_sites_own_clicks_but_not_its_own_page_views` |
| CB-2 | `backend/tests/integration/test_cloudflare.py::test_a_day_kept_again_replaces_the_rows_before_it`; `test_auth.py` (`alembic check`: model = migration); `backend/tests/unit/test_cloudflare_history.py::test_rows_keep_the_total_and_the_top_rows_of_each_list_with_cut_keys_added` |
| CB-3 | `backend/tests/unit/test_cloudflare_history.py` (planner, pencere, tur: kapalı / kaydet / atla / dur, istemci hataları, ayar kapısı, test ortamında başlamaz); `backend/tests/integration/test_cloudflare.py::test_a_run_keeps_the_days_cloudflare_gives`, `::test_only_one_worker_runs_the_history_at_a_time` |
| CB-4 | `backend/tests/integration/test_cloudflare.py::test_without_the_settings_…`, `::test_with_cloudflare_…`, `::test_when_cloudflare_fails_…`; `admin/tests/test_visits.py::test_with_cloudflare_the_start_page_…`, `::test_without_the_token_…`, `::test_when_cloudflare_fails_…`, `::test_an_unknown_period_…` |
| CB-5 | `backend/tests/unit/test_cloudflare_history.py` (aralık testleri); `backend/tests/integration/test_cloudflare.py::test_the_history_sums_…`, `::test_a_bad_range_…`; `admin/tests/test_visits.py::test_the_history_page_…`, `::test_a_long_range_…` |
| CB-6 | `site/tests/test_clicks.py` (kendi site, iç ağ, IPv6 grubu, 2 sn tekrar, beacon uçtan uca); `site/tests/test_insights.py::test_beacon_counts_allowed_clicks_only`, `::test_beacon_ignores_bots` |
| CB-7 | `site/tests/test_security.py::test_cloudflare_beacon_is_blocked_unless_turned_on` |
| PB-1 | `backend/tests/unit/test_cloudflare_history.py::test_without_any_of_the_three_settings_…`, `::test_the_history_task_never_starts_in_the_test_environment`; bütün test takımları token olmadan yeşil |
| PB-2 | `site/tests/test_insights.py` (flush, hız sınırı, kapanışta gönderim); `backend/tests/integration/test_content.py` analytics testi değişmeden yeşil |
| PB-3 | `backend/tests/integration/test_cloudflare.py::test_only_panel_users_read_the_visitor_numbers`; `backend/tests/unit/test_security.py` izin tablosu testi; `lint-imports` (arch-backend, arch-site, arch-admin) |
| PB-4 | `site/tests/test_security.py::test_security_headers_and_csp` değişmeden yeşil, `::test_cloudflare_beacon_is_blocked_unless_turned_on` (kapalı hâl) |
| PB-5 | `backend/tests/integration/test_content.py` okunma sayacı testi değişmeden yeşil |
