# Canlıya alma

Bu şablon, birden çok sitenin çalıştığı ortak bir sunucuya göre hazırlandı:
- kod `/opt/<proje>` altında durur (git clone),
- container'lar Docker Compose ile çalışır,
- veritabanı ortak `main-db-postgres` içinde, **projeye ait bir kullanıcı ve veritabanıyla** tutulur,
- önde Nginx ve Let's Encrypt vardır.

Aşağıda proje adı `pybase` olarak geçiyor; kendi proje adınızı yazın.

## Ne nerede

| Parça | Nerede | Dışarıya |
|---|---|---|
| Site | container `site`, `127.0.0.1:8091` | Nginx → `https://example.com` |
| Panel | container `admin`, `127.0.0.1:8092` | Nginx → `https://admin.example.com` |
| Dosya deposu | container `storage`, `127.0.0.1:8093`, veri `/opt/pybase/data/storage` | Nginx → `https://example.com/media/` (yalnızca okuma) |
| Backend (API) | container `backend`, port açık değil | Kapalı. Mobil uygulama gelince `deploy/nginx/api.conf` kullanılır. |
| Veritabanı | `main-db-postgres` içinde `pybase` veritabanı ve kullanıcısı | Kapalı |

## 0 · Ön kontrol (sunucuda hiçbir şeyi değiştirmez)

```bash
docker ps --format '{{.Names}}  {{.Ports}}'
sudo ss -ltnp | grep -E ':(8091|8092|8093)\b'      # boş olmalı
docker network ls | grep postgres-network
```

Port doluysa `.env`'deki `*_HOST_PORT` değerlerini ve `deploy/nginx/` dosyalarını birlikte değiştirin.

## 1 · Kodu al

```bash
sudo mkdir -p /opt/pybase && sudo chown "$USER:$USER" /opt/pybase
git clone <repo-url> /opt/pybase && cd /opt/pybase
mkdir -p data/storage && chmod 700 data
```

## 2 · .env

```bash
cp deploy/env.production.example .env && chmod 600 .env
python3 scripts/set_env.py --server --security
python3 scripts/set_env.py --google                 # panel adresi: https://admin.example.com
python3 scripts/set_env.py --cloudflare             # ziyaret sayıları (aşağıda "Cloudflare Web Analytics")
nano .env                                           # SITE_PUBLIC_BASE_URL, ADMIN_PUBLIC_URL, INITIAL_SUPERADMINS
grep -v '^#' .env | grep -v '^$' | cut -d= -f1      # yalnızca adlar
```

## 3 · Veritabanı kullanıcısı ve veritabanı

```bash
PW=$(grep '^DB_PASSWORD=' .env | cut -d= -f2-)
echo "CREATE ROLE pybase LOGIN PASSWORD :'pw';" | docker exec -i main-db-postgres psql -U <master> -d postgres -v ON_ERROR_STOP=1 -v pw="$PW"
unset PW
docker exec main-db-postgres psql -U <master> -d postgres -c 'CREATE DATABASE pybase OWNER pybase;'
```

## 4 · Başlat

```bash
docker compose -f docker-compose.prod.yaml config --quiet
docker compose -f docker-compose.prod.yaml up -d --build      # önce migrate (tek seferlik), sonra servisler
docker compose -f docker-compose.prod.yaml ps
curl -fsS http://127.0.0.1:8091/healthz && curl -fsSI http://127.0.0.1:8092/login | head -1
```

## 5 · Nginx ve TLS

```bash
sudo cp deploy/nginx/site.conf /etc/nginx/sites-available/example.com
sudo cp deploy/nginx/admin.conf /etc/nginx/sites-available/admin.example.com
# server_name, portlar ve /media/ hedefindeki bucket adı düzenlenir
sudo ln -s /etc/nginx/sites-available/example.com /etc/nginx/sites-enabled/
sudo ln -s /etc/nginx/sites-available/admin.example.com /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d example.com -d admin.example.com
```

## Cloudflare Web Analytics (ziyaret sayıları)

Bu şablondan yapılan projelerde ziyaret ve sayfa görüntülemeyi site değil, Cloudflare sayar
(ADR 0002). Kurulum:

1. Cloudflare panelinde: **Analytics & Logs > Web Analytics**. Site eklenir ve "automatic setup"
   açılır; Cloudflare betiğini proxy'lediği sayfalara kendisi koyar.
2. `.env`'de `CLOUDFLARE_WEB_ANALYTICS_BEACON=true`. Bu, sitenin CSP'sinde Cloudflare'in betiğine ve
   rapor adresine izin verir. Kapalıyken Cloudflare hiçbir şey sayamaz.
3. Bir API token oluşturulur: **My Profile > API Tokens > Create Custom Token**, izin yalnızca
   "Account > Account Analytics > Read". Hesap kimliği (Account ID) ve sitenin "site tag" değeri
   (Web Analytics'te sitenin JS parçasındaki `token`) 32 onaltılık karakterdir.
4. Sunucuda: `python3 scripts/set_env.py --cloudflare` (token ekranda görünmez), sonra
   `docker compose -f docker-compose.prod.yaml up -d backend site`.
5. Kontrol: backend açıldıktan yaklaşık 2 dakika sonra loglarda
   `cloudflare history: N planned, N saved, 0 failed` satırı görünür. İlk tur Cloudflare'in elinde
   kalan yaklaşık 6 ayı (182 gün) çeker; sonra her 6 saatte bir son iki gün yenilenir. Paneldeki
   günlük sayılar Cloudflare panelindekilerle aynı olmalı.

Notlar:
- `cloudflare_daily_stats` tablosu kalıcıdır; Cloudflare 184 günden eskisini sildiği için bu
  tablo **yedeğe dahildir** ve geri getirilemez. Canlı veritabanı hiçbir zaman yerelden yazılmaz.
- Token yoksa ya da reddedilirse panel bunu açıkça söyler, site ve panel çalışmaya devam eder.
- `migrate` servisi `0002_cloudflare_daily_stats` migration'ını uygular; güncellemeden önce
  veritabanı yedeği alınır.

## Güncelleme

```bash
cd /opt/pybase && git pull
docker compose -f docker-compose.prod.yaml up -d --build      # migrate yeniden çalışır, sonra servisler
```

Geri dönmek için önceki commit'e ya da tag'e `git checkout` yapılır ve aynı komut çalıştırılır.
Migration'ın geri alınması gerekiyorsa `docker compose -f docker-compose.prod.yaml run --rm migrate alembic downgrade -1`.

## Yedek

- Veritabanı:
  `docker exec main-db-postgres pg_dump -U pybase -d pybase --no-owner > /opt/backups/pybase-$(date +%F).sql`
- Dosyalar: `tar czf /opt/backups/pybase-files-$(date +%F).tgz -C /opt/pybase/data storage`
- İkisi birlikte alınır; dosya anahtarları veritabanında durur.

## Bilinen tuzaklar (şablonda düzeltildi)

Bu şablondan üretilen projelerde daha önce görülen hatalar ve şablondaki çözümleri:

- **CI'da çıkış kodu 126.** Windows'ta oluşturulan repoda `scripts/check` çalıştırılabilir bitini
  kaybeder ve `./scripts/check` 126 ile düşer. CI bu yüzden `sh scripts/check` çalıştırır. Yeni
  repoda ilk commit'ten önce: `git update-index --chmod=+x scripts/check` (kontrol:
  `git ls-files -s scripts/check` → `100755`).
- **Yüklenen dosyaya Nginx 403.** Disk deposu (`STORAGE_BACKEND=local`) dosyayı `tempfile.mkstemp`
  ile yazar; bu dosya 0600 doğar ve başka kullanıcıyla çalışan Nginx okuyamaz. `LocalFileStorage`
  yeniden adlandırmadan önce 0644 yapar (birim testi var).
- **Boş değer "ayarlı" sayılıyordu.** `.env`'deki `X=` ya da compose'daki `${X:-}` boş metin olarak
  gelir; örneğin boş `TURNSTILE_SECRET_KEY` captcha'yı açıyordu. Üç uygulamanın ayarları
  `env_ignore_empty=True` kullanır: boş değer ayarlanmamış sayılır, varsayılan geçerlidir.
- **Her ziyaretçi Docker ağ geçidi gibi görünüyordu.** uvicorn `--proxy-headers` ile varsayılan
  olarak yalnızca 127.0.0.1'e güvenir; Docker'ın port yönlendirmesinde istek ağ geçidi adresinden
  gelir. Üretim compose'unda backend ve site `--forwarded-allow-ips=*` ile çalışır: port yalnızca
  127.0.0.1'de açık (site) ya da hiç açık değil (backend), yani başlığı yalnızca Nginx/iç ağ
  gönderebilir. Panel (gunicorn) istemci adresini kullanmaz.

