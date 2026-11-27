# ADR 0002: Ziyaretleri Cloudflare sayar, site yalnızca süzülmüş tıklamaları sayar

- Status: Accepted
- Date: 2026-11-27
- Spec: `specs/active/0002-ziyaretler-cloudflare.md`

## Bağlam
Şablonun sitesi sayfa görüntüleme ve ziyaretleri sunucu tarafında kendisi sayıyordu
(`PageViewMiddleware`). Sunucu bir isteğin insandan mı bottan mı geldiğini iyi ayıramaz: kendini bot
diye tanıtmayan her istek ziyaret sayılır. Bu şablondan yapılan bizesor'da kendi sayacımız günde
yüzlerce, binlerce sahte ziyaret gösterdi. Aynı dönemde Cloudflare Web Analytics, aynı iş için ST'de
günde 10 civarı gösteriyordu.

Cloudflare Web Analytics yalnızca gerçek bir tarayıcının betiği çalıştırdığı sayfaları sayar ve
bilinen botları ayıklar. Ama veriyi yaklaşık 184 gün tutar. bizesor bu kararı spec 0026'da verdi ve
canlıda kullanıyor.

## Karar
Bu şablondan yapılan her projede:
- **Ziyaret ve sayfa görüntüleme Cloudflare Web Analytics'ten gelir.** Site bunları kendisi saymaz ve
  backend'e bildirmez. `PageViewMiddleware` kodu ve testi kalır, yalnızca eklenmez; nasıl geri
  açılacağı `site/app/__init__.py`'de yazılıdır.
- **Cloudflare'in günlük sayıları kalıcıdır.** Backend bunları 6 saatte bir `cloudflare_daily_stats`
  tablosuna yazar. Cloudflare eski günleri silse de bizdeki geçmiş kalır. Kurallar (hangi günler, kaç
  satır, hatada ne olur) bizesor'dakiyle aynıdır (`docs/domain.md` BR-12–BR-14).
- **Site yalnızca süzülmüş tıklamaları sayar.** Bir tıklama sitenin kendi sayfasından gelmeli; bot,
  iç ağ adresi ya da 2 saniye içinde tekrar olmamalı (BR-15).
- Panel ziyaret sayılarını her zaman "Kaynak: Cloudflare Web Analytics" notuyla gösterir. Cloudflare
  ayarlı değilse ya da yanıt vermezse bunu söyler, uydurma sayı göstermez.

## Sonuçlar
- Projenin Cloudflare arkasında olması ve Web Analytics'in açık olması gerekir. Değilse panel
  "Cloudflare anahtarı tanımlı değil" der; ziyaret sayısı olmaz.
- Cloudflare'in 184 günden eski verisi geri getirilemez: kalıcı geçmiş, projenin Cloudflare'e
  bağlandığı günden yaklaşık 6 ay öncesinden başlar. `cloudflare_daily_stats` yedeğe dahildir.
- Bot süzmeyi biz yapmayız; Cloudflare'in yöntemine güveniriz. Cloudflare'in betiği engelleyen
  tarayıcılar (reklam engelleyici) sayılmaz; sayılar gerçekten biraz düşük olabilir, ama şişmez.
- Makale okunma sayacı (`count_view`, BR-7) bu karardan etkilenmez. O da botla şişebilir; ayrı bir
  karar olarak açık kalır.
- Şablonda site ve panel ayrı alan adlarındadır: site, panele girmiş kullanıcının tıklamalarını
  ayıramaz. Tek alan adında çalışan bir proje bu süzgeci `site/app/clicks.py`'ye ekleyebilir.
