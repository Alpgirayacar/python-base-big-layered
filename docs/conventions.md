# Conventions

## Dil
- Sohbet ve belgeler Türkçedir.
- Kod tanımlayıcıları, string'ler, yorumlar, loglar, hata kodları, veritabanı adları, API alanları,
  branch adları ve commit mesajları **İngilizcedir**. Bu kuralı `scripts/check` içindeki `no-turkish`
  adımı `.py` dosyalarında denetler.
- İstisnalar:
  - Türkçe arayüz metni yalnızca Jinja şablonlarında durur. Python bir kod döndürür
    (`code: "slug_taken"`), Türkçe karşılığı şablondadır.
  - Türkçe karakter gereken veri tabloları JSON dosyalarında tutulur
    (`service/data/transliteration.json`, `tests/data/*.json`).
  - İçerik verisinin kendisi (başlıklar, metinler) Türkçedir; bu kod değil, veridir.

## Sürümler
- Python 3.14 ve uv. Her uygulamanın kendi `pyproject.toml`'u, `uv.lock`'u ve `.venv`'i vardır.
- Backend: FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, Uvicorn.
- Panel: Flask 3, Flask-WTF, Gunicorn. Site: FastAPI ve Jinja2.
- PostgreSQL 18 (canlıdaki ortak sunucuda 16 olabilir, şema buna uyumludur). Dosya deposu S3
  uyumludur.

## Nesne yönelimli tasarım kuralları
- **Tek sorumluluk:** her sınıfın tek bir işi vardır.
  - Repository satır okur ve yazar.
  - Servis kural uygular.
  - Presenter şemaya çevirir.
  - Adaptör dış servisle konuşur.
- **Bağımlılık tersine çevirme:** servisler soyut sınıflara bağlıdır (`FileStorage`,
  `IdentityVerifier`, `CaptchaVerifier`). Somut sınıf yalnızca `app/container.py` içinde seçilir.
- **Açık/kapalı:** yeni modül, var olan sınıfları değiştirmeden eklenir (`docs/extending.md`).
  Ortak davranış taban sınıflarda durur (`SqlRepository[T]`, `SluggedRepository[T]`,
  `NamedEntityService[T]`, mixin'ler). Farklılık hook metotlarıyla ya da strateji sınıflarıyla
  sağlanır (ör. `FileValidator` alt sınıfları).
- **Bağımlılık enjeksiyonu:** servisler bağımlılıklarını kurucu metotta alır. Global durum yoktur.
  Zaman da bir bağımlılıktır (`Clock`, testte `FixedClock`).
- **Unit of Work:** bir use case bir transaction'dır. Repository commit etmez; servis en sonda
  `uow.commit()` çağırır.
- Girişler değiştirilemez dataclass olarak tanımlanır (`ArticleInput`, `UserChange`). API şemaları
  servise sızmaz.

## Adlandırma
- PEP 8. Tablolar çoğul ve `snake_case`. Ara tablolar `<tekil>_<çoğul>` biçimindedir
  (`article_tags`).
- API yolları `/api/v1/<çoğul-kaynak>` biçimindedir. JSON alanları `snake_case`. Dışarıya birincil
  anahtar olarak `slug` (dosyalarda UUID) gösterilir, sayısal id gösterilmez.
- Hata kodları İngilizce ve `snake_case`'tir (`article_published`, `file_type_not_allowed`).

## Hata yönetimi
- Beklenen her hata `core/errors.py`'deki `AppError` ailesinden biridir. Durum kodunu sınıf belirler.
- İstisna yutulmaz: `except Exception: pass` yasaktır.

## Veri kuralları
- Birincil anahtar `bigint identity` olur.
- Zaman damgaları `timestamptz`, UTC olarak saklanır. Naive `datetime` yasaktır (ruff `DTZ`).
- Sabit değer listeleri PostgreSQL `ENUM` değil, `varchar` + `CHECK` olarak tutulur. Koddaki tek
  kaynak `app/models` sabitleridir.
- Kısıt adları adlandırma kuralından gelir (`pk_`, `fk_`, `uq_`, `ck_`, `ix_`).
- Dosyalar için tam URL değil, depolama anahtarı saklanır.
- Sayfalamada `limit` (varsayılan 20, en fazla 100) ve `offset` kullanılır. Yanıt
  `{items, total, limit, offset}` biçimindedir.
