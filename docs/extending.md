# Yeni modül ekleme rehberi

Her yeni özellik aynı kalıbı izler. Bu sayede şablon büyüdükçe dağılmaz ve bir yapay zekâ
asistanına verilen prompt da aynı yere iner. Örnek olarak "Etkinlikler" (`Event`) modülü
anlatılıyor.

## 1. Model: `backend/app/models/<alan>.py`

```python
class Event(SlugMixin, PublishableMixin, TimestampMixin, Entity):
    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint(not_blank("title"), name="title_not_blank"),
        CheckConstraint(slug_format(), name="slug_format"),
        CheckConstraint(publishable_checks()[0], name="status_valid"),
        CheckConstraint(publishable_checks()[1], name="published_has_date"),
    )
    title: Mapped[str] = mapped_column(String(TITLE_MAX_LENGTH))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    poster_file_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("stored_files.id", ondelete="SET NULL"))
```

- Veritabanında tutulabilen her kural CHECK ya da UNIQUE kısıtı olarak yazılır.
- `models/__init__.py` dosyasına eklenir.
- Dosya bağlanıyorsa:
  - Tek dosya için yabancı anahtar kolonu eklenir ve
    `repositories/files.py:StoredFileRepository._referenced` listesine bir satır yazılır.
  - Birden çok dosya için `models/files.py:OWNER_TYPES` listesine `"event"` eklenir.

## 2. Migration

```bash
cd backend
docker compose up -d db
DATABASE_URL=postgresql+psycopg://<user>:<pw>@127.0.0.1:5432/<db> uv run alembic revision --autogenerate -m "events" --rev-id 0002
uv run ruff format migrations
```

Üretilen dosya gözden geçirilir. Kısıt adları `op.f(...)` ile gelir. Entegrasyon testindeki
`alembic check` adımı model ile migration'ın ayrıştığını yakalar.

## 3. Repository: `backend/app/repositories/<alan>.py`

```python
class EventRepository(SluggedRepository[Event]):
    model = Event
    def upcoming(self, now: datetime, page: PageRequest) -> Page[Event]: ...
```

`UnitOfWork.__init__` içine `self.events = EventRepository(self.session)` eklenir. Repository
commit etmez ve iş kuralı içermez.

## 4. Servis: `backend/app/service/events.py`

```python
@dataclass(frozen=True)
class EventInput: ...

class EventService:
    def __init__(self, uow: UnitOfWork, files: FileService, slugs: SlugGenerator, clock: Clock) -> None: ...
    def create(self, data: EventInput) -> Event: ...   # kurallar burada, sonunda uow.commit()
```

- Beklenen hatalar `core/errors.py`'deki türlerle verilir (`NotFoundError`, `RuleViolationError("event_full")`).
- `service/registry.py` içindeki `ServiceRegistry`'ye bir `@cached_property def events(self)` eklenir.
- Dış bir servis gerekiyorsa önce `integrations/` içine bir soyut sınıf ve bir uygulama yazılır.
  `container.py` uygulamayı seçer, `Dependencies`'e eklenir.

## 5. API: `backend/app/api/schemas/<alan>.py` ve `backend/app/api/routes/<alan>.py`

- Giriş şemaları `InputModel`'den türetilir (bilinmeyen alan reddedilir). Çıkış şemaları
  `OutputModel`'den türetilir.
- Uçlar yalnızca `services.events.*` çağırır ve sonucu şemaya çevirir. Uçlarda iş kuralı olmaz.
- `api/router.py`'ye `router.include_router(events.router)` eklenir.
- **`api/permissions.py`'deki `RULES` tablosuna her uç için bir satır eklenir.** Eklenmezse
  `test_every_endpoint_is_in_the_permission_table` testi kırmızı olur.
- Site yalnızca yayımlanmış kaydı görmeli. Bu karar serviste `published_only` parametresiyle
  verilir, uçta değil.

## 6. Testler

- Birim testleri (`tests/unit/`): saf kurallar (slug, doğrulama, hesaplama).
- Entegrasyon testleri (`tests/integration/`, `pytestmark = pytest.mark.integration`): API
  üzerinden uçtan uca. Rol denetimini, kuralları ve dosya bağlantısını kapsar. Gereken yardımcılar
  `tests/integration/conftest.py` içinde: `Api.headers_for(role)`, `api.site`, `upload(...)`.

## 7. Site ve panel

- **Site:**
  - `site/app/api_client.py` içinde `ApiClient`'a bir okuma metodu eklenir.
  - Yeni yol sabiti `paths.py`'ye yazılır, route ve şablon eklenir.
- **Panel:**
  - `admin/app/` içinde `BackendClient`'a metotlar eklenir.
  - Bir blueprint ve form şablonları eklenir.
  - Backend hata kodlarının Türkçe karşılıkları ilgili şablon parçasına yazılır.

## 8. Bitti mi?

`./scripts/check` yeşil olmalı. Ardından `docs/domain.md` dosyasına yeni kavram ve kurallar
(BR-n) eklenir.
