# Domain

Şablonun ortak kavramları aşağıda. Her proje kendi kavramlarını bu dosyaya ekler ve kurallarını
BR-n numarasıyla yazar. Her kural en az bir testle korunur.

## Kavramlar

| Kavram | Tablo | Açıklama |
|---|---|---|
| Panel kullanıcısı | `admin_users` | Google adresiyle giren kişi. Rolü `superadmin`, `admin` ya da `editor` olur. Şifre tutulmaz. |
| Oturum | `auth_sessions`, `refresh_tokens` | Bir girişin ömrü. Refresh token tek kullanımlıktır. |
| Dosya | `stored_files` | Depodaki bir dosya: görsel, ses ya da belge. Rastgele anahtarla saklanır. |
| Ek | `file_attachments` | Bir nesneye bir rolde bağlı, sıralı dosyalar (ör. makale belgeleri). |
| Makale | `articles` | Başlık, slug, özet, HTML gövde, SEO alanları, durum, kapak, ses, ekler. |
| Kategori | `categories` | Ağaç yapısında (`parent_id`). Bir makalenin en fazla bir kategorisi olur. |
| Etiket | `tags`, `article_tags` | Serbest etiketler. Bir makalenin çok sayıda etiketi olabilir. |
| Yazar | `authors`, `article_authors` | Makalenin sıralı yazar listesi (`position`). Avatarı bir dosyadır. |
| İletişim mesajı | `contact_messages` | Ziyaretçi formu. Durumu `new`, `read` ya da `archived` olur. |
| Site ayarı | `site_settings` | Anahtara bağlı JSON değeri (ör. `home.hero`). Site bunları okur. |
| Yönlendirme | `redirects` | Eski bir site yolunun yeni yolu (301 ya da 302) ve tıklanma sayısı. |
| Günlük olay | `site_events_daily` | Sitenin kendi tıklama toplamları: gün, tür, ad, cihaz, kaynak. Sayfa görüntüleme artık yazılmaz (eski satırlar kalır). |
| Cloudflare günü | `cloudflare_daily_stats` | Cloudflare Web Analytics'in bir günlük sayıları: toplam ziyaret ve sayfa görüntüleme, ayrıca o günün en çok görüntülenen 100 sayfası, ülkesi, kaynağı ve cihazı. Kalıcıdır. |
| Denetim kaydı | `audit_log` | Panel kullanıcısının her yazma isteği. |

## İş kuralları

- **BR-1:** Slug ASCII'dir, küçük harflidir ve kelimeler tek tire ile ayrılır. Türkçe harfler
  dönüştürülür (`service/data/transliteration.json`). Slug kendi türü içinde benzersizdir; çakışmada
  `-2`, `-3`... eklenir.
- **BR-2:** Yayımlanmış bir makalenin yayın tarihi vardır (CHECK kısıtı). İlk yayında tarih yoksa o an
  atanır.
- **BR-3:** Yalnızca taslak makale silinebilir. Yayımlanmış makale önce taslağa çekilir.
- **BR-4:** Yayımlanmış bir makalenin slug'ı değişince eski adresten yenisine 301 yönlendirmesi
  yazılır. Eski yönlendirmeler de yeni adrese çevrilir, böylece zincir tek adımda kalır.
- **BR-5:** Makale gövdesi kaydedilmeden önce izin listesine göre temizlenir. Özet boşsa gövdeden
  üretilir.
- **BR-6:** Kullanımdaki kategori, etiket ve yazar silinemez. Alt kategorisi olan kategori silinemez.
  Bir kategori kendi altına taşınamaz.
- **BR-7:** Okunma sayacı bir ziyaretçi özeti için 24 saatte bir kez artar. Taslak makale sayılmaz.
- **BR-8:** Dosyanın türü içeriğinden belirlenir. Bir alan yalnızca kendi türünde dosya kabul eder
  (kapak → görsel, ses → MP3, belge → PDF/DOCX). Bağlı bir dosya silinemez (409 `file_in_use`).
  Değiştirilen ya da sahibi silinen dosya depodan da silinir.
- **BR-9:** En az bir etkin superadmin her zaman kalır. Kimse kendi rolünü değiştiremez, kendini
  durduramaz ya da silemez. Rol değişince ve kullanıcı durdurulunca oturumları kapanır.
- **BR-10:** Aynı e-posta adresinden 24 saatte en fazla 5 iletişim mesajı kabul edilir.
- **BR-11:** İstatistik günü Europe/Istanbul saatine göre hesaplanır. Site yalnızca dünü, bugünü ve
  yarını bildirebilir; daha eski ya da ileri günler atılır.
- **BR-12 (ziyaret sayıları, ADR 0002):** Ziyaret ve sayfa görüntüleme Cloudflare Web Analytics'ten
  gelir; site bunları kendisi saymaz. Cloudflare yalnızca gerçek bir tarayıcının betiği çalıştırdığı
  sayfaları sayar ve bilinen botları ayıklar. Panel bu sayıları her zaman "Kaynak: Cloudflare Web
  Analytics" notuyla gösterir. Cloudflare ayarlı değilse ya da yanıt vermezse bunu söyler; uydurma
  ya da eski bir sayıyı güncelmiş gibi göstermez.
- **BR-13 (kalıcı Cloudflare geçmişi):** Cloudflare veriyi yaklaşık 184 gün tutar; günlük sayıları
  bizim veritabanımızda kalıcıdır. Her tur:
  - Bugünü çekmez (gün bitmedi).
  - Dünü ve önceki günü her turda yeniden çeker ve eskinin yerine yazar (Cloudflare geç gelen
    raporları birkaç saat ekler).
  - 182 güne kadar daha eski günlerden yalnızca kayıtlı olmayanları çeker; sıra yeniden eskiye gider,
    günler arasında 1 saniye beklenir.
  - Bir günü yeniden yazarken o günün eski satırları silinir; aynı gün iki kez sayılmaz.
  - Her listeden (sayfalar, ülkeler, kaynaklar, cihazlar) o günün ilk 100 satırı saklanır; 300
    karaktere kesilince aynı ada düşen satırlar toplanır.
  - Token reddedilirse (`auth`) tur durur. Geçici hatada (`http`, `query`) o gün atlanır, sonraki turda
    yeniden denenir.
- **BR-14 (geçmiş tarih aralığı):** Varsayılan aralık, dün dahil son 12 takvim ayıdır (içinde
  bulunulan ayın 11 ay öncesinin 1'inden düne). Aralık en fazla 10 yıl (3660 gün) olabilir. Geçersiz
  tarih ya da ters sıralı aralıkta `invalid`, çok uzun aralıkta `too_long` notuyla varsayılana
  dönülür. Günlük tablo yalnızca en fazla 93 günlük aralıkta gösterilir; aylık tablo her zaman.
- **BR-15 (tıklama süzgeci):** Bir tıklama ancak şu koşulların hepsi sağlanırsa sayılır:
  - Ad sitenin izin listesindedir (`CLICK_NAMES`).
  - Bot değildir.
  - İstek sitenin kendi sayfasından gelir: `Sec-Fetch-Site: same-origin`; bu başlık yoksa `Origin`
    sitenin kendi alan adıdır. İkisi de yoksa sayılmaz.
  - Adres iç ağ adresi değildir (loopback, Docker, ev ağı, link-local).
  - Aynı adres grubu (IPv4 adresi ya da IPv6 /64), aynı tarayıcı ve aynı ad 2 saniye içinde
    yeniden gelirse bir kez sayılır.

  Panele girmiş kullanıcının tıklamaları süzülmez: panel ayrı bir alan adındadır ve oturum çerezi
  siteye gelmez, site kimin girdiğini bilemez.
- **Açık karar:** Makale okunma sayacı (BR-7, `POST /articles/{slug}/views`) da kendini bot diye
  tanıtmayan isteklerle şişebilir. Bu iş onu değiştirmez; ayrı bir karar gerekir.
