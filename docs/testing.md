# Testing

## Sözleşme
- Her kabul kriteri en az bir teste bağlanır. Her iş kuralı (BR-n) en az bir testle korunur.
- Testler yalnızca durum kodunu değil davranışı doğrular.
- Bütün test takımı `scripts/check` içinde çalışır: her yerde tek bir komut.

## Yerleşim
- `backend/tests/unit/`: veritabanı kullanmaz. Saf kuralları, doğrulayıcıları, token'ları ve izin
  tablosunu test eder.
- `backend/tests/integration/` (`@pytest.mark.integration`): gerçek PostgreSQL üzerinde, API
  üzerinden uçtan uca çalışır. Depo bellekte tutulur (`MemoryStorage`), Google yerine sahte bir
  doğrulayıcı kullanılır (`FakeIdentity`).
- `site/tests/`, `admin/tests/`: API, `respx` ile taklit edilir.
- Ortak yardımcılar `tests/support.py` içinde: örnek JPEG, PNG, DOCX ve PDF üretimi, `override(app, ...)`.

## Veritabanı
- Testler `DATABASE_URL`'i **hiç okumaz**: o değişken geliştirme veritabanını gösterebilir ve testler
  tabloları boşaltır. Test veritabanının adresi `TEST_DATABASE_URL`'dir.
- `scripts/check` geçici bir PostgreSQL açar (compose projesi `pybase-check`, port 56432), testleri
  çalıştırır ve aynı adımda `down -v` ile siler, test kırmızı bitse bile.
- IDE'den ya da düz `uv run pytest` ile çalıştırınca test oturumu kendi geçici veritabanını açar
  (`pybase-ide`, port 56433) ve sonunda siler.
- Oturum başında `alembic upgrade head` çalışır. `alembic check` testi model ile migration'ın
  ayrışmasını yakalar. Her testten sonra tablolar `TRUNCATE` edilir.
- SQLite kullanılmaz: PostgreSQL'e özgü davranışlar (CHECK, `ON CONFLICT`, `timestamptz`) SQLite'ta
  doğrulanamaz.

## Kaynak temizliği
- Hiçbir adım arkasında süreç ya da container bırakmaz.
- xdist, dmypy ya da cache klasörü kullanılmaz (`-p no:cacheprovider`, `--no-cache`).

## Mutlaka test edilenler
- İzin tablosunun eksiksiz olması (`test_every_endpoint_is_in_the_permission_table`).
- Kimlik: token'ın süresi, imzası, `aud`/`iss` alanları, refresh rotasyonu ve tekrar kullanımda
  oturumun iptali.
- Rol sınırları: editor, admin ve superadmin. Site anahtarı taslak görmez.
- Dosya: türün içerikten belirlenmesi, EXIF silme, zip bombası, değiştirmede eski dosyanın silinmesi.
- HTML temizliği: script, olay niteliği ve `javascript:` bağlantısı kalmaz.
