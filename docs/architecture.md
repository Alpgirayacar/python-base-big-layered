# Architecture

## Genel bakış

Tek repoda üç Python uygulaması var. Veritabanına yalnızca `backend` bağlanır. Site ve panel
backend'e HTTP ile bağlanır. İleride gelecek mobil uygulama da aynı API'yi kullanır.

```
Tarayıcı ──HTML──► site/ (FastAPI+Jinja2) ──X-Api-Key, okuma──────┐
Tarayıcı ──HTML──► admin/ (Flask) ─────────Bearer access token────┼─► backend/ api → service ─┬─► repositories ─► PostgreSQL
Mobil (ileride) ──JSON────────────────────Bearer access token────┘                          └─► integrations ─► S3 / Google / Turnstile / Cloudflare
Tarayıcı ◄── dosyalar doğrudan depodan (/media/); veritabanında yalnızca depolama anahtarı durur
```

## Backend katmanları

Katmanlar yukarıdan aşağıya sıralı. Bir katman yalnızca altındakileri çağırabilir; ters yön
import-linter ile yasaklanmıştır.

| Katman | Sorumluluk | Temel sınıflar |
|---|---|---|
| `app.api` | HTTP: giriş doğrulama (Pydantic, `extra="forbid"`), kimlik ve izin denetimi, şemaya çevirme | `authorize` (koruyucu), `permissions.RULES`, `Presenter`, `schemas/*` |
| `app.service` | İş kuralları (use case'ler). Her modülün kendi sınıfı vardır. | `ArticleService`, `FileService`, `AuthService`, `NamedEntityService[T]`, `ServiceRegistry` |
| `app.repositories` | Satır okuma ve yazma; commit etmez | `SqlRepository[T]`, `UnitOfWork`, modül repository'leri |
| `app.integrations` | Dış servis adaptörleri (soyut sınıf + somut uygulama) | `FileStorage` → `S3FileStorage` / `LocalFileStorage`, `IdentityVerifier` → `GoogleIdTokenVerifier`, `CaptchaVerifier`, `CloudflareAnalyticsClient` + `CachedCloudflare` |
| `app.models` | SQLAlchemy modelleri ve veritabanı kısıtları | `Entity`, `TimestampMixin`, `SlugMixin`, `PublishableMixin` |
| `app.core` | Ayarlar, hata türleri, loglama, saat, sayfalama, hız sınırı | `Settings`, `AppError` ailesi, `Clock`, `Page[T]` |

`app.container` kompozisyon köküdür (composition root): somut sınıfları ayarlara göre seçip
`Dependencies`'i kurar. `app.main` uygulamayı kuran fabrikadır (factory). İkisi de katmanların
dışındadır.

### Bir isteğin yolculuğu

1. `api/router.py`: her uç `authorize`'dan geçer. Koruyucu önce çağıranı tanır (Bearer token ya da
   site anahtarı), sonra `permissions.RULES` tablosuna bakar. Tabloda olmayan uç yalnızca
   superadmin'e açıktır.
2. `deps.get_services`: istek için tek bir `UnitOfWork` açar ve `ServiceRegistry` verir. Servisler
   ilk kullanıldıklarında oluşturulur; hepsi aynı transaction'ı paylaşır.
3. Servis kuralı uygular, repository'leri kullanır ve en sonda `commit()` çağırır. Beklenen her hata
   bir `AppError` alt sınıfıdır. `main.py`'deki tek bir handler onu problem+json'a çevirir.
4. `Presenter`, entity'yi API şemasına çevirir (dosya URL'leri yalnızca burada kurulur).
5. Panel kullanıcısının yazma işlemleri `AuditMiddleware` tarafından `audit_log` tablosuna yazılır.

## Dosya deposu

- Her dosya `stored_files` tablosunda bir satırdır. Satırda rastgele anahtar, tür, boyut, sha256,
  temizlenmiş orijinal ad, boyutlar ve süre tutulur. Veritabanında URL tutulmaz, yalnızca anahtar
  tutulur; adres çalışma anında `STORAGE_PUBLIC_BASE_URL` + anahtar olarak kurulur.
- **Nesnelere bağlantı:**
  - Tek dosyalık bir rol, entity üzerinde yabancı anahtarla bağlanır
    (`articles.cover_file_id`, `articles.audio_file_id`, `authors.avatar_file_id`).
  - Bir rolde birden çok dosya olabiliyorsa bağlantı `file_attachments` tablosunda tutulur
    (`owner_type` + `owner_id` + `role` + `position` + `title`). Örnek: makalenin ek belgeleri.
    Yeni bir sahip türü için `models/files.py:OWNER_TYPES`'a bir değer ve bir migration eklenir.
- **Akış:** önce yükleme yapılır (`POST /files`, tür içerikten doğrulanır), sonra bağlama
  (entity formu dosyanın `id`'sini gönderir).
- **Temizlik:** değiştirilen ya da sahibi silinen dosya aynı transaction'da katalogdan düşer. Byte'lar
  commit'ten sonra depodan silinir. Hiç bağlanmamış yüklemeler 24 saat sonra
  `FileService.purge_orphans()` ile temizlenir.
- **Depo seçimi:** `STORAGE_BACKEND=s3` (yerelde SeaweedFS, canlıda SeaweedFS, R2 ya da S3) veya
  `local` (disk klasörü, Nginx salt okunur sunar).

## Kimlik ve oturum

Ayrıntılar `docs/security.md` dosyasında. Kısaca:
- Giriş yalnızca Google ile yapılır.
- Access token 15 dakika geçerlidir (HS256).
- Refresh token opak ve tek kullanımlıktır. Her kullanımda yenilenir; tekrar kullanılırsa oturum
  iptal edilir.
- Rol her istekte veritabanından okunur.

## Ziyaret sayıları (ADR 0002)

- Ziyaret ve sayfa görüntüleme Cloudflare Web Analytics'ten gelir; site bunları kendisi saymaz.
- Backend'in `lifespan`'ındaki `CloudflareHistoryTask`, açılıştan 2 dakika sonra ve sonra 6 saatte
  bir Cloudflare'in günlük sayılarını `cloudflare_daily_stats` tablosuna yazar. Ortam `test` ise ya da
  üç Cloudflare ayarından biri eksikse başlamaz. Canlıda birden çok worker vardır; PostgreSQL
  advisory lock (`Database.exclusive`) bir turu tek worker'a bırakır.
- Panel sayıları yalnızca API'den okur: `GET /analytics/cloudflare` (7/30/90 gün, canlı) ve
  `GET /analytics/cloudflare/history` (kayıtlı günler, tarih aralığı).
- Tıklamaları site sayar ve süzer (`site/app/clicks.py`), her dakika `POST /analytics/events` ile
  backend'e gönderir.

## Yasak bağımlılıklar (testle denetlenir)

| # | Kural | Nasıl denetlenir |
|---|---|---|
| FD-1 | `admin/` backend kodunu import etmez ve veritabanına bağlanmaz | `admin-deps-policy` + import-linter |
| FD-2 | `app.api`; `app.models`, `app.repositories`, `app.integrations` ve `sqlalchemy` import etmez | import-linter |
| FD-3 | `boto3`, `botocore` ve `httpx` yalnızca `app.integrations` içinde kullanılır | import-linter |
| FD-4 | Tek ORM SQLAlchemy 2, tek migration aracı Alembic; uygulama kodunda elle SQL yazılmaz | review |
| FD-5 | Tek paket yöneticisi uv | `deps-policy` |
| FD-6 | Kodda sır olmaz, sırlar ortam değişkeninden okunur | review + `Settings` |
| FD-7 | `site/` backend kodunu import etmez ve veritabanına bağlanmaz | `site-deps-policy` + import-linter |
| FD-8 | `app.repositories` servisleri ve entegrasyonları çağırmaz | import-linter |

## Kapsam dışı (bilinçli olarak)

- Mobil uygulama. API hazır: `POST /auth/google` (`client: "mobile"`), refresh ve logout.
- Ziyaretçi üyeliği, yorumlar, newsletter. Proje gerektirirse modül olarak eklenir
  (`docs/extending.md`).
- Çoklu dil.
