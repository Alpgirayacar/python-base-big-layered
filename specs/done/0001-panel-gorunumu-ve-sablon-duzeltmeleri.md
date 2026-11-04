# Spec 0001 — Panel görünümü ve şablon düzeltmeleri (mini)

- Status: Shipped
- Mode: lite
- Plan: bu dosyanın sonunda ("Plan")
- Source: kullanıcı isteği (sohbet, 2026-11-03): bizesor.com kurulumunda bulunan şablon hataları + nötr panel tasarımı
- Design: kardeş paneller `bizesor` (`app/static/css/admin.css`) ve `hristiyanilahiler/admin` (`static/css/panel.css`) düzeni; renkler beyaz + koyu bej (`python-base-web` ile aynı belirteçler)

## Intent
Bu şablondan üretilen her projede tekrar eden dört hatayı (CI 126, 0600 dosya izinleri, boş ortam
değişkenlerinin "ayarlı" sayılması, Docker arkasında ziyaretçi IP'si) kökten düzeltmek ve Flask
paneline siteye özgü hiçbir şey içermeyen, nötr, kullanıma hazır bir görünüm vermek.

## Changed behavior
- [x] CB-1 — CI `sh scripts/check` ile çalışır; `scripts/check` git'te 100755 kipindedir.
- [x] CB-2 — Yerel klasör deposuna yazılan dosya 0644 kipindedir (Nginx başka kullanıcıyla okur).
- [x] CB-3 — Üç uygulamanın ayarlarında boş değer (`X=` / `${X:-}`) "ayarlanmamış" sayılır; varsayılan geçerlidir.
- [x] CB-4 — Üretim compose'unda uvicorn servisleri `--forwarded-allow-ips=*` ile çalışır ve nedeni yorumda yazılıdır.
- [x] CB-5 — Panel: koyu bej sol menü (simgeli, yalnızca rolün gördüğü öğeler), üst çubukta kullanıcı + çıkış, kartlar, süzgeç çubukları, durum rozetli tablolar, form kartları, bildirimler, ortalanmış giriş kartı, dar ekranda menü düğmesi. Marka yeri: uygulama adı (`ADMIN_APP_NAME`) + "Yönetim Paneli". Metin kontrastı ≥ 4.5:1.

## Preserved behavior
- [x] PB-1 — Bütün form alan adları, CSRF alanları ve yollar aynıdır (mevcut panel testleri değişmeden geçer).
- [x] PB-2 — Panelde satır içi script/style/olay özniteliği yoktur; CSP aynıdır (`unsafe-inline` yok).
- [x] PB-3 — Her panel sayfası ortak yerleşimi (`layout.html` → `base.html`) kullanır.

## Out of scope
- `python-base-web` deposu (ayrı oturumda güncelleniyor).
- Panelin davranışı, yeni ekranlar, backend API'si.
- Admin gunicorn'u: istemci IP'si kullanılmıyor (oran sınırı backend'de), `--proxy-headers` gerekmiyor.

## Definition of Done
- [x] `scripts/check` green
- [ ] Independent review done — insan kararıyla atlandı (2026-11-04): gerçek proje değil, şablon
- [x] Criterion ↔ evidence table complete (aşağıda; ekran görüntüsü yerine tarayıcıda elle bakış)
- [x] Spec moved to `specs/done/` (immutable there)

## Plan
1. CI: `.github/workflows/check.yml` → `sh scripts/check`; ilk commit'te `scripts/check` +x.
2. `LocalFileStorage.put`: yeniden adlandırmadan önce `os.chmod(temp, 0o644)` + kip testi (Windows'ta atlanır).
3. Backend, site, admin `SettingsConfigDict(env_ignore_empty=True)` + her biri için birim testi.
4. `docker-compose.prod.yaml`: backend ve site uvicorn komutlarına yorum (bayrak zaten vardı).
5. Panel: `base.html` + `layout.html` (kabuk), `_ui.html` (simgeler, rozet, başlık makroları), `admin.css` (bej belirteçler), `menu.js`; 23 şablon yeni sınıflarla.
6. Test: her sayfa şablonu `layout.html`/`base.html`'den türer; marka adı ve menü görünürlüğü.
7. Belgeler: README, `docs/deployment.md`, `docs/security.md`/`architecture.md` ilgili yerler.
8. `scripts/check` yeşil, tarayıcıda bakış, commit + push.

## Evidence
| Ölçüt | Kanıt |
|---|---|
| CB-1 | `.github/workflows/check.yml` (`sh scripts/check`); `git ls-files -s scripts/check` → `100755` |
| CB-2 | `backend/tests/unit/test_files.py::test_local_storage_files_are_readable_by_the_web_server` (Windows'ta atlanır, CI/Docker'da çalışır) |
| CB-3 | `test_empty_env_values_count_as_not_set` (backend `test_security.py`, site `test_security.py`, admin `test_config.py`) |
| CB-4 | `docker-compose.prod.yaml` backend ve site `command` yorumları |
| CB-5 | `admin/tests/test_layout.py`; sahte backend ile tarayıcıda giriş, liste, form, ayar sayfaları ve 375 px menü düğmesi denendi, CSP hatası yok |
| PB-1 | `admin/tests/test_pages_render.py`, `test_articles.py`, `test_guards.py` değişmeden yeşil |
| PB-2 | `admin/tests/test_config.py::test_no_inline_scripts_styles_or_handlers_in_templates`, `test_guards.py` (CSP'de `unsafe-inline` yok) |
| PB-3 | `admin/tests/test_layout.py::test_every_page_extends_the_shared_skeleton` |

