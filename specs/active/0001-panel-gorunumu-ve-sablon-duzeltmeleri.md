# Spec 0001 — Panel görünümü ve şablon düzeltmeleri (mini)

- Status: In progress
- Mode: lite
- Plan: bu dosyanın sonunda ("Plan")
- Source: kullanıcı isteği (sohbet, 2026-11-03): bizesor.com kurulumunda bulunan şablon hataları + nötr panel tasarımı
- Design: kardeş paneller `bizesor` (`app/static/css/admin.css`) ve `hristiyanilahiler/admin` (`static/css/panel.css`) düzeni; renkler beyaz + koyu bej (`python-base-web` ile aynı belirteçler)

## Intent
Bu şablondan üretilen her projede tekrar eden dört hatayı (CI 126, 0600 dosya izinleri, boş ortam
değişkenlerinin "ayarlı" sayılması, Docker arkasında ziyaretçi IP'si) kökten düzeltmek ve Flask
paneline siteye özgü hiçbir şey içermeyen, nötr, kullanıma hazır bir görünüm vermek.

## Changed behavior
- [ ] CB-1 — CI `sh scripts/check` ile çalışır; `scripts/check` git'te 100755 kipindedir.
- [ ] CB-2 — Yerel klasör deposuna yazılan dosya 0644 kipindedir (Nginx başka kullanıcıyla okur).
- [ ] CB-3 — Üç uygulamanın ayarlarında boş değer (`X=` / `${X:-}`) "ayarlanmamış" sayılır; varsayılan geçerlidir.
- [ ] CB-4 — Üretim compose'unda uvicorn servisleri `--forwarded-allow-ips=*` ile çalışır ve nedeni yorumda yazılıdır.
- [ ] CB-5 — Panel: koyu bej sol menü (simgeli, yalnızca rolün gördüğü öğeler), üst çubukta kullanıcı + çıkış, kartlar, süzgeç çubukları, durum rozetli tablolar, form kartları, bildirimler, ortalanmış giriş kartı, dar ekranda menü düğmesi. Marka yeri: uygulama adı (`ADMIN_APP_NAME`) + "Yönetim Paneli". Metin kontrastı ≥ 4.5:1.

## Preserved behavior
- [ ] PB-1 — Bütün form alan adları, CSRF alanları ve yollar aynıdır (mevcut panel testleri değişmeden geçer).
- [ ] PB-2 — Panelde satır içi script/style/olay özniteliği yoktur; CSP aynıdır (`unsafe-inline` yok).
- [ ] PB-3 — Her panel sayfası ortak yerleşimi (`layout.html` → `base.html`) kullanır.

## Out of scope
- `python-base-web` deposu (ayrı oturumda güncelleniyor).
- Panelin davranışı, yeni ekranlar, backend API'si.
- Admin gunicorn'u: istemci IP'si kullanılmıyor (oran sınırı backend'de), `--proxy-headers` gerekmiyor.

## Definition of Done
- [ ] `scripts/check` green
- [ ] Independent review done; real findings fixed, noise rejected with written rationale
- [ ] Criterion ↔ evidence table complete for CB-* **and** PB-* (UI: before/after screenshots)
- [ ] Spec moved to `specs/done/` (immutable there)

## Plan
1. CI: `.github/workflows/check.yml` → `sh scripts/check`; ilk commit'te `scripts/check` +x.
2. `LocalFileStorage.put`: yeniden adlandırmadan önce `os.chmod(temp, 0o644)` + kip testi (Windows'ta atlanır).
3. Backend, site, admin `SettingsConfigDict(env_ignore_empty=True)` + her biri için birim testi.
4. `docker-compose.prod.yaml`: backend ve site uvicorn komutlarına yorum (bayrak zaten vardı).
5. Panel: `base.html` + `layout.html` (kabuk), `_ui.html` (simgeler, rozet, başlık makroları), `admin.css` (bej belirteçler), `menu.js`; 23 şablon yeni sınıflarla.
6. Test: her sayfa şablonu `layout.html`/`base.html`'den türer; marka adı ve menü görünürlüğü.
7. Belgeler: README, `docs/deployment.md`, `docs/security.md`/`architecture.md` ilgili yerler.
8. `scripts/check` yeşil, tarayıcıda bakış, commit + push.
