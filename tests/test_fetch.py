"""Step 5: polite fetching (robots.txt + delays). No real network is used."""

from newscorr.fetch import PoliteFetcher, Response

ROBOTS = "User-agent: *\nDisallow: /private/\n"


class OfflineFetcher(PoliteFetcher):
    """PoliteFetcher with the network swapped for a dictionary of fake pages."""

    def __init__(self, pages):
        super().__init__("TestBot/1.0", per_host_delay=0)
        self.pages = pages
        self.requested = []

    def _raw_get(self, url, headers=None):
        self.requested.append(url)
        status, text = self.pages.get(url, (404, ""))
        return Response(url=url, status=status, text=text, headers={})


def test_allowed_and_disallowed_paths():
    f = OfflineFetcher({"https://site.com/robots.txt": (200, ROBOTS)})
    assert f.allowed("https://site.com/news/1")
    assert not f.allowed("https://site.com/private/2")


def test_robots_is_downloaded_once_per_site():
    f = OfflineFetcher({"https://site.com/robots.txt": (200, ROBOTS)})
    f.allowed("https://site.com/a")
    f.allowed("https://site.com/b")
    assert f.requested.count("https://site.com/robots.txt") == 1


def test_missing_robots_means_allowed():
    f = OfflineFetcher({})  # robots.txt returns 404
    assert f.allowed("https://site.com/anything")


def test_get_returns_none_when_disallowed():
    f = OfflineFetcher({"https://site.com/robots.txt": (200, ROBOTS)})
    assert f.get("https://site.com/private/2") is None
    assert "https://site.com/private/2" not in f.requested
