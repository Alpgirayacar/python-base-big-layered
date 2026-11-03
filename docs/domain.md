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
| Günlük olay | `site_events_daily` | Sayfa görüntüleme ve tıklama toplamları: gün, tür, ad, cihaz, kaynak. |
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
