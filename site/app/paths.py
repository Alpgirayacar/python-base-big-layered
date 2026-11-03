"""Every public URL of the site, in one place. No other module or template writes a path string.

The defaults are English; a project may translate them here (and only here).
"""


class Paths:
    HOME = "/"
    ARTICLES = "/articles"
    ARTICLE = "/articles/{slug}"
    CATEGORY = "/categories/{slug}"
    TAG = "/tags/{slug}"
    SEARCH = "/search"
    CONTACT = "/contact"
    BEACON = "/e"
    HEALTH = "/healthz"
    ROBOTS = "/robots.txt"
    SITEMAP = "/sitemap.xml"
    STATIC = "/static"

    @staticmethod
    def article(slug: str) -> str:
        return Paths.ARTICLE.format(slug=slug)

    @staticmethod
    def category(slug: str) -> str:
        return Paths.CATEGORY.format(slug=slug)

    @staticmethod
    def tag(slug: str) -> str:
        return Paths.TAG.format(slug=slug)

    @staticmethod
    def static(name: str) -> str:
        return f"{Paths.STATIC}/{name}"
