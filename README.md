# python-base-big-layered

Katmanlı içerik sitesi projeleri için **başlangıç şablonu**. Yeni bir proje sıfırdan yazılmaz; bu
repo kopyalanır, adı değiştirilir ve projeye özel modüller eklenir.

- **`backend/`**: FastAPI, yalnızca JSON API (`/api/v1`). Veritabanına bağlanan tek uygulama.
  İş kurallarının hepsi burada durur.
- **`site/`**: FastAPI + Jinja2. Herkese açık siteyi sunucuda render eder. Veriyi yalnızca API'den
  okur (`X-Api-Key`).
- **`admin/`**: Flask yönetim paneli. Veritabanına bağlanmaz, her işlemi API üzerinden yapar. Giriş
  yalnızca Google ile yapılır.
- **Mobil uygulama (ileride):** API'yi panelle aynı şekilde kullanır (Google ID token → access ve
  refresh token).

Hazır gelen modüller:
- Makaleler (HTML editör, DOCX/PDF içe aktarma, kapak, ses, ek belgeler).
- Kategoriler (ağaç yapısında), etiketler, yazarlar (sıralı).
- Dosya deposu (S3/SeaweedFS ya da disk).
- İletişim mesajları, site ayarları ve 301 yönlendirmeleri.
- Ziyaret ve sayfa görüntüleme sayıları Cloudflare Web Analytics'ten gelir; günlük sayılar kalıcı
  olarak saklanır (ADR 0002). Site yalnızca süzülmüş tıklamaları sayar. Makale okunma sayacı.
- Panel kullanıcıları ve rolleri, denetim kaydı (audit log).

Herkese açık sitenin tasarımı bilerek boş bırakıldı: her projenin tasarımı farklıdır ve projeyle
birlikte yapılır.

Panelin ise hazır, **nötr** bir görünümü var (spec 0001): beyaz yüzeyler, koyu bej sol menü
(simgeli; yalnızca rolün gördüğü öğeler), üst çubukta oturum açan kullanıcı ve çıkış, kartlar,
süzgeç çubukları, durum rozetli tablolar, form kartları, bildirimler, ortalanmış giriş kartı ve dar
ekranda menü düğmesi. Hiçbir siteye ait ad, logo ya da metin yoktur: marka yerinde uygulamanın adı
(`APP_NAME` → `ADMIN_APP_NAME`) ve "Yönetim Paneli" yazar. Renkler yalnızca
`admin/app/static/admin.css` başındaki belirteçlerde (`--sidebar`, `--primary`, `--bg` …) durur;
bir proje kendi renklerine geçmek için yalnızca onları değiştirir. Satır içi script/style yoktur
(CSP); simgeler `admin/app/templates/_ui.html` içinde satır içi SVG'dir.

Mimari ve kurallar: [`AGENTS.md`](AGENTS.md) → [`docs/`](docs/). Yeni modül eklemenin adımları:
[`docs/extending.md`](docs/extending.md).

## Gerekenler

- [uv](https://docs.astral.sh/uv/) (`uv python install 3.14`)
- Docker Desktop (Linux container modu)
- Git. Windows'ta `scripts/` altındaki komutlar **Git Bash** ile çalışır.
  İlk klonlamadan sonra bir kez çalıştırın: `git config core.autocrlf input`

## Yerelde çalıştırma

```bash
cp .env.example .env
python scripts/set_env.py --security    # JWT_SECRET, SITE_API_KEY, ADMIN_SECRET_KEY, VIEW_SALT
docker compose up -d --build            # db + migrate + backend + site + admin + storage
docker compose ps                       # hepsi "healthy" olmalı
```

| Ne | Adres |
|---|---|
| Site | http://localhost:8080 |
| Panel | http://localhost:9090 (`.env`'de `DEV_LOGIN=true` iken "Geliştirici girişi") |
| API dokümanı | http://localhost:8000/api/docs (`API_DOCS_ENABLED=true` iken) |
| Dosya deposu (S3) | http://127.0.0.1:8333 |
| PostgreSQL | `127.0.0.1:5432` (`POSTGRES_HOST_PORT`) |

Bu portları başka bir proje kullanıyorsa `.env`'deki `*_HOST_PORT` değerlerini değiştirin.

**Google girişi:**
1. Google Cloud'da "Web application" türünde bir OAuth istemcisi oluşturun. Yetkili dönüş adresi:
   `<ADMIN_PUBLIC_URL>/login/google/callback`.
2. `python scripts/set_env.py --google` komutunu çalıştırın.
3. `.env`'deki `INITIAL_SUPERADMINS` satırına ilk yöneticinin e-postasını yazın.

Kod değişince sunucular kendiliğinden yeniden başlar. Bu dosyalardan biri değişirse yeniden derleyin:
`pyproject.toml`, `uv.lock`, `Dockerfile` → `docker compose up -d --build`. `.env` değişirse →
`docker compose up -d --force-recreate`.

```bash
docker compose logs backend --tail 40
docker compose run --rm migrate          # migration'ları yeniden uygula
docker compose down                      # durdur (veri volume'de kalır)
docker compose down -v                   # DİKKAT: veritabanı ve dosyalar da silinir
```

## Doğrulama: `scripts/check`

"İş bitti mi?" sorusunun tek cevabı şu komuttur (Git Bash, repo kökünde):

```bash
./scripts/check
```

Sırasıyla şunları çalıştırır:
- bağımlılık politikaları,
- Python dosyalarında Türkçe karakter yasağı,
- ruff, mypy (strict) ve import-linter (katman kuralları),
- üç uygulamanın birim testleri,
- geçici bir PostgreSQL üzerinde entegrasyon testleri.

Geçici veritabanı aynı adımda silinir, arkada hiçbir şey kalmaz.

## Yeni proje başlatma

1. Bu repoyu yeni bir klasöre kopyalayın (`git clone` → `git remote set-url origin <yeni-repo>`).
2. Proje adını `pybase` yerine yazın: `.env.example` (`APP_NAME`, `COMPOSE_PROJECT_NAME`,
   `POSTGRES_*`), `deploy/`, üç `pyproject.toml` dosyasındaki `name` alanı.
3. `docs/domain.md` dosyasına projenin kendi kavramlarını yazın. Yeni modülleri
   [`docs/extending.md`](docs/extending.md) adımlarıyla ekleyin.
4. Tasarımı `site/app/templates` ve `site/app/static` altına yapın.

## Yapı

```
backend/   app/{api,service,repositories,integrations,models,core}/ · migrations/ · tests/{unit,integration}/
site/      app/ (FastAPI + Jinja2) · tests/
admin/     app/ (Flask + Jinja2) · tests/
docs/      architecture · domain · conventions · security · testing · deployment · extending · decisions/
specs/     active/ (süren işler) · done/ (yayınlananlar)
scripts/   check · check.conf · set_env.py
deploy/    env.production.example · nginx/
```
