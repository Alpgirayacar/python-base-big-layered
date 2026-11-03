# ADR 0001: Katmanlı şablon, Google ile giriş, kendi token'larımız

- Status: Accepted
- Date: 2026-10-30

## Bağlam
Birbirine benzeyen birkaç içerik sitesi yaptık: Hristiyan Vaazlar, Sağlam Temel (ST) ve
Uyanış Gençliği. Ortak özellikleri makale, ses, belge, admin paneli ve tıklama istatistiği. Bundan
sonra hiçbir proje sıfırdan yazılmayacak. İleride mobil uygulama da gelebilir.

## Karar
- Hristiyan Vaazlar'ın yapısı temel alındı: `backend` (tek veritabanı sahibi, JSON API), `site`
  ve `admin` (ikisi de yalnızca HTTP).
- Servisler, Hristiyan Vaazlar'daki fonksiyon modüllerinin yerine **sınıflar** olarak yazıldı:
  Repository, UnitOfWork, Service, Registry ve Container. Amaç yeni modüllerin aynı kalıpla
  eklenebilmesi (`docs/extending.md`).
- Giriş **yalnızca Google** ile yapılır. Backend Google ID token'ını doğrular ve kendi access
  token'ını (15 dakika) ve refresh token'ını (tek kullanımlık, rotasyonlu) verir. Panel ve mobil
  aynı uçları kullanır. Hristiyan Vaazlar'daki "panel kendi JWT'sini imzalar" modeli mobil
  uygulamaya genişlemediği için bırakıldı.
- Makale editörü ST'deki gibi çalışır: HTML gövde, araç çubuğu ve DOCX/PDF içe aktarma. ST'deki
  boşluklar kapatıldı: gövde temizleniyor, yüklenen dosyanın türü içerikten denetleniyor, eski
  dosyalar siliniyor.
- Dosyalar bir katalog tablosunda tutulur (`stored_files`). Tek dosyalık roller yabancı anahtarla,
  çok dosyalık roller `file_attachments` tablosuyla bağlanır.

## Sonuçlar
- Projeye özel her özellik `docs/extending.md` adımlarıyla eklenir.
- Küçük siteler için ayrı bir şablon var: `python-base-web`. Tek uygulama, `/admin`, doğrudan
  veritabanı. Servis ve repository katmanları bu şablonla aynıdır; bir site büyürse bu şablona geçiş
  kolaydır.
