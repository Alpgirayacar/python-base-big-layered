# Security

Her plan ve her review bu kurallara uyar. Şablondaki varsayılanlar güvenli taraftadır; bir projede
gevşetmek gerekirse bunun gerekçesi bir ADR'ye (`docs/decisions/`) yazılır.

## Sırlar

- Sırlar repoya, spec'lere ve sohbete girmez. `.env` dosyası gitignore'dadır; şablonu
  `.env.example`'dır.
- Sırları şu komutlar üretir:
  - `python scripts/set_env.py --security`: `JWT_SECRET`, `SITE_API_KEY`, `ADMIN_SECRET_KEY`, `VIEW_SALT`.
  - `--server`: veritabanı şifresi ve depo anahtarları.
  - `--cloudflare`: Cloudflare Web Analytics token'ı (ekranda görünmez), hesap kimliği ve site
    etiketi. Token'a yalnızca "Account > Account Analytics > Read" yetkisi verilir.
  - Sırlar ekrana basılmaz ve sunucuda yeniden üretilir; geliştirici makinesinden kopyalanmaz.
- `Settings`, 32 karakterden kısa sırlarla başlamayı reddeder. Hata mesajı ayarın adını söyler,
  değerini söylemez.
- Loglarda URL içindeki `key=`/`token=` değerleri maskelenir (`core/logging.py:scrub`).
- Cloudflare token'ı yalnızca `Authorization` başlığında gider; hata ve loglarda yalnızca hata kodu
  (`auth`, `http`, `query`) görünür. Hesap kimliği ve site etiketi 32 onaltılık karakter değilse sorguya
  hiç girmez.

## Kimlik doğrulama (AuthN)

- **Giriş yalnızca Google ile yapılır.** Panel OpenID Connect akışını (yetki kodu + PKCE + state
  + nonce) kendisi yürütür ve aldığı ID token'ı `POST /api/v1/auth/google` ile backend'e verir.
- **Backend'in ID token denetimi** (`integrations/identity.py`):
  - İmza Google'ın yayımladığı anahtarlarla doğrulanır (RS256).
  - `iss` Google olmalı, `aud` bizim istemci kimliklerimizden biri olmalı (`GOOGLE_CLIENT_IDS`).
  - `exp` denetlenir ve `email_verified=true` olmalı.
- Adres `admin_users` tablosunda yoksa ya da kullanıcı durdurulmuşsa yanıt 403 `user_not_allowed`
  olur. "Bilinmiyor" ile "durdurulmuş" aynı cevabı alır, böylece adres listesi yoklanamaz.
- **Access token:** bizim JWT'miz, HS256, 15 dakika.
  - İçindeki alanlar: `iss`, `aud`, `typ=access`, `sub` (kullanıcı), `sid` (oturum), `iat`,
    `nbf`, `exp`, `jti`.
  - Yalnızca HS256 kabul edilir (`none` reddedilir).
  - **Rol token'dan okunmaz.** Her istekte kullanıcı ve oturum veritabanından yüklenir; durdurulan
    kullanıcı ya da iptal edilen oturum bir sonraki istekte dışarıda kalır.
- **Refresh token:** opak (32 rastgele bayt) ve tek kullanımlıktır. Veritabanında yalnızca sha256
  özeti tutulur. Her yenilemede yeni bir çift verilir. **Kullanılmış bir token tekrar gelirse oturumun
  tamamı iptal edilir** (çalınma tespiti). Oturum ömrü `REFRESH_TOKEN_DAYS` ile belirlenir.
- Rol değişince ya da kullanıcı durdurulunca açık oturumları kapanır. Çıkış (`/auth/logout`) oturumu
  iptal eder.
- **Site → API:** `X-Api-Key: <SITE_API_KEY>`, sabit zamanlı karşılaştırmayla (`hmac.compare_digest`).
  Site anahtarı yalnızca okuma uçlarına ve sitenin dar yazma uçlarına geçer (iletişim, sayaç,
  istatistik). Site **yalnızca yayımlanmış** içeriği görür; bu karar serviste verilir.
- Giriş uçlarında süreç içi hız sınırı vardır (`AUTH_RATE_LIMIT_PER_MINUTE`). Canlıda Nginx'te de
  bir sınır vardır (`deploy/nginx/api.conf`).
- **Geliştirici girişi:** `/auth/dev-login`, yalnızca `AUTH_DEV_LOGIN=true` iken çalışır.
  `ENVIRONMENT=production` iken backend bu ayar açıkken başlamaz.

## Yetkilendirme (AuthZ)

- **Varsayılan olarak her şey yasaktır.** Hangi uca kimin girebileceği tek bir tabloda durur
  (`backend/app/api/permissions.py`). Tabloda olmayan uç yalnızca superadmin'e açıktır. Bir test,
  her ucun tabloda olduğunu ve tabloda olup da var olmayan uç kalmadığını denetler.
- Roller: `superadmin` > `admin` > `editor`. Her rol, altındakilerin yapabildiği her şeyi yapabilir.
  - **Editor:** içerik, dosyalar ve istatistik (Cloudflare ziyaret sayıları dahil; yalnızca okuma).
  - **Admin:** editörün yaptıkları ile mesajlar, ayarlar ve yönlendirmeler.
  - **Superadmin:** yukarıdakilerin hepsi ile kullanıcılar ve denetim kaydı.
- Kurallar:
  - En az bir etkin superadmin her zaman kalır.
  - Kimse kendi rolünü değiştiremez, kendini durduramaz ya da silemez.
- Panel menüde gizleme yapar ama asıl denetim her zaman backend'dedir.
- Denetim kaydı: panel kullanıcısının her yazma isteği `audit_log` tablosuna yazılır (zaman,
  e-posta, rol, yöntem, yol, sonuç). İstek gövdesi ve IP yazılmaz.

## Giriş ve çıkış

- **Doğrulama:**
  - Her API girişi bir Pydantic modeliyle doğrulanır; tanımsız alan reddedilir (`extra="forbid"`)
    ve uzunluklar sınırlıdır.
  - Doğrulama hatasında gönderilen değerler yanıta geri yazılmaz.
- **Hata yanıtları:** RFC 9457 problem+json biçimindedir. Yanıtta yığın izi, SQL, dosya yolu ya da
  sır bulunmaz. 500 hatası yalnızca `request_id` döner.
- **HTML:**
  - Makale gövdesi `HtmlSanitizer` ile izin listesine göre temizlenir (`nh3`): script, style,
    iframe, olay nitelikleri ve `javascript:` bağlantıları gider.
  - Görsel yalnızca kendi depomuzdan gelebilir.
  - Bağlantılara `rel="noopener noreferrer nofollow"` eklenir.
  - Jinja autoescape her yerde açıktır. `|safe` yalnızca temizlenmiş makale gövdesinde kullanılır.
- **Başlıklar:**
  - API'de CSP `default-src 'none'`, ayrıca `nosniff`, `X-Frame-Options: DENY`,
    `Cache-Control: no-store`, `Referrer-Policy` ve `Permissions-Policy` gönderilir.
  - Site ve panelde sıkı bir CSP vardır: satır içi script, style ya da olay niteliği yoktur.
  - Sitenin CSP'si Cloudflare Web Analytics betiğine yalnızca `CLOUDFLARE_WEB_ANALYTICS_BEACON=true`
    iken izin verir: `script-src`'ye `https://static.cloudflareinsights.com`, `connect-src`'ye
    `https://cloudflareinsights.com` eklenir. Kapalıyken CSP betiği engeller ve Cloudflare hiçbir şey
    saymaz. Panelin CSP'si bu ayardan etkilenmez.
    Panelin görünümü tek bir CSS dosyası, menü düğmesi ve onay soruları JS dosyalarıdır
    (`admin/app/static/`); `admin/tests/test_layout.py` ve `test_config.py` bunu denetler.
  - HSTS uygulamada değil, Nginx'te ayarlanır.
- **Yönlendirmeler:** kaynak ve hedef yalnızca site içi yoldur (`/` ile başlar, `//` ya da `/\` ile
  başlamaz, kontrol karakteri içermez). Kural veritabanında CHECK kısıtı olarak durur, böylece open
  redirect mümkün olmaz.
- **Sorgular:** yalnızca SQLAlchemy ifadeleri kullanılır (parametreli). LIKE desenleri kaçışlanır
  (`like_pattern`).

## Dosya yükleme

- Tür, dosyanın **içeriğinden** belirlenir; adına ya da beyan edilen türe bakılmaz.
  - Görsel: JPEG, PNG ya da WebP. Yeniden kaydedilir, böylece EXIF/GPS bilgisi silinir. Piksel
    sınırı vardır (decompression bomb).
  - Ses: gerçek bir MP3 olmalı; süresi okunur.
  - Belge: PDF olmalı (şifreli olmamalı) ya da DOCX olmalı. DOCX, zip bombasına karşı açılmadan önce
    denetlenir.
- Boyut sınırları: `IMAGE_MAX_MB`, `AUDIO_MAX_MB`, `DOCUMENT_MAX_MB`. Yükleme belleğe sınırdan
  fazla okunmaz.
- Depoda rastgele bir anahtar kullanılır. Kullanıcının verdiği ad yalnızca temizlenmiş haliyle,
  indirme adı olarak saklanır.
- Depoya yalnızca backend yazar. Ziyaretçi tek tek dosyaları okuyabilir: Nginx `/media/` altında
  yalnızca GET ve HEAD geçirir; listeleme ve sorgu parametresi kabul edilmez.

## Ağ

- PostgreSQL'in, deponun ve backend'in portları dışarı açılmaz. Yerelde bile yalnızca
  `127.0.0.1`'e bağlanır, `0.0.0.0`'a asla.
- Canlıda TLS zorunludur; HSTS ve hız sınırı Nginx'te ayarlanır.

## Kişisel veri (KVKK)

- Ziyaretçi istatistiği yalnızca günlük toplamlardan oluşur. IP, çerez ya da kimlik tutulmaz.
  - Ziyaret ve sayfa görüntülemeyi Cloudflare Web Analytics sayar (çerezsiz). `cloudflare_daily_stats`
    yalnızca Cloudflare'in günlük toplamlarını tutar; ziyaretçiyi tanıtan hiçbir şey yoktur.
  - Tıklama süzgecinin 2 saniyelik tekrar denetimi yalnızca bellekte, adres grubu + tarayıcı + ad
    özetini (sha256) en fazla 10 000 kayıt tutar; adres düz saklanmaz ve hiçbir yere gönderilmez.
- Okunma sayacı için site `HMAC(VIEW_SALT, IP+UA)` değerini gönderir. Ham IP backend'e ulaşmaz;
  özetler 24 saat sonra silinir.
- İletişim mesajları yalnızca admin ve üstü rollere açıktır.

## Canlıya çıkış kontrol listesi

- [ ] `.env` sunucuda `set_env.py --server --security` ile üretildi, `chmod 600`.
- [ ] `ENVIRONMENT=production`; `AUTH_DEV_LOGIN` ve `API_DOCS_ENABLED` kapalı (compose dosyası
  bunları sabitler).
- [ ] Panelin `ADMIN_SECURE_COOKIES=true` ve `ADMIN_PUBLIC_URL` adresi https. Google istemcisinde
  canlı dönüş adresi tanımlı.
- [ ] Backend, PostgreSQL ve depo portları dışarıya kapalı. Nginx'te TLS ve HSTS açık.
- [ ] `pip-audit` (CI) temiz.

## Bağımlılıklar

- Yeni bir bağımlılık plan aşamasında gerekçesiyle önerilir. Lisansı (MIT, BSD ya da Apache),
  bakım durumu ve CVE kaydı kontrol edilir. `uv add` ile eklenir ve `uv.lock` aynı commit'e girer.
