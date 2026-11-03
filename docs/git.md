# Git

- Varsayılan branch `main`'dir ve korunur; doğrudan commit atılmaz.
- Branch adları: `feature/<spec-no>-<kısa-ad>`, `fix/<kısa-ad>`, `refactor/<spec-no>-<kısa-ad>`.
  Branch adları İngilizcedir.
- Commit'ler Conventional Commits biçimindedir ve İngilizcedir: `feat(articles): document import`.
  Yeni bir migration içeren PR'ın açıklamasında bu belirtilir ("contains migration"), çünkü iki
  paralel migration "multiple heads" hatası verir.
- PR'lar squash merge ile birleştirilir. CI (`scripts/check`, pip-audit, Docker build) yeşil olmadan
  merge edilmez.
- Force push ve paylaşılan branch'te geçmişi yeniden yazmak yasaktır. Geri almak için `git revert`
  kullanılır.
- Deploy sırası: önce migration ayrı bir adımda çalışır (`migrate` servisi), sonra uygulamalar
  başlar. Migration uygulama açılışında çalışmaz.
