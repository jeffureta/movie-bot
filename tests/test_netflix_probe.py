import unittest
from unittest.mock import MagicMock

from moviebot.models import VerificationSource, VerificationStatus
from moviebot.verify.netflix_probe import NetflixGeoProbe
from moviebot.verify.socks5 import Socks5Error


def _make_conn_factory(status: int, body: bytes):
    def factory(**kwargs):
        conn = MagicMock()
        resp = MagicMock()
        resp.status = status
        resp.read.return_value = body
        conn.getresponse.return_value = resp
        return conn

    return factory


class TestNetflixGeoProbe(unittest.TestCase):
    def test_200_with_playable_markers_returns_verified(self) -> None:
        html = b'<html><head><meta property="og:title" content="Aurora Protocol"></head><body>"playable":true "videoId":81234567</body></html>'
        probe = NetflixGeoProbe(
            username="u",
            password="p",
            connection_factory=_make_conn_factory(200, html),
        )
        res = probe.probe("81234567", "US", "us.socks.nordhold.net")
        self.assertEqual(res.status, VerificationStatus.VERIFIED)
        self.assertEqual(res.source, VerificationSource.NORDVPN_SOCKS5)
        self.assertEqual(res.country, "US")

    def test_404_or_unavailable_markers_returns_unavailable(self) -> None:
        probe_404 = NetflixGeoProbe(
            username="u",
            password="p",
            connection_factory=_make_conn_factory(404, b"Not Found"),
        )
        self.assertEqual(
            probe_404.probe("81234567", "GB", "gb.socks.nordhold.net").status,
            VerificationStatus.UNAVAILABLE,
        )

        probe_remind = NetflixGeoProbe(
            username="u",
            password="p",
            connection_factory=_make_conn_factory(200, b"<html>Remind Me when available</html>"),
        )
        self.assertEqual(
            probe_remind.probe("81234567", "GB", "gb.socks.nordhold.net").status,
            VerificationStatus.UNAVAILABLE,
        )

    def test_403_429_socks5_error_timeout_ambiguous_return_inconclusive_without_creds(self) -> None:
        for status in (403, 429):
            probe = NetflixGeoProbe(
                username="secret_u",
                password="secret_p",
                connection_factory=_make_conn_factory(status, b"blocked"),
            )
            res = probe.probe("81234567", "US", "us.socks.nordhold.net")
            self.assertEqual(res.status, VerificationStatus.INCONCLUSIVE)

        def failing_factory(**kwargs):
            raise Socks5Error("proxy failed")

        probe_err = NetflixGeoProbe(
            username="secret_u",
            password="secret_p",
            connection_factory=failing_factory,
        )
        res_err = probe_err.probe("81234567", "US", "us.socks.nordhold.net")
        self.assertEqual(res_err.status, VerificationStatus.INCONCLUSIVE)
        self.assertNotIn("secret_u", res_err.detail)
        self.assertNotIn("secret_p", res_err.detail)

        probe_ambig = NetflixGeoProbe(
            username="u",
            password="p",
            connection_factory=_make_conn_factory(200, b"<html><body>generic page</body></html>"),
        )
        self.assertEqual(
            probe_ambig.probe("81234567", "US", "us.socks.nordhold.net").status,
            VerificationStatus.INCONCLUSIVE,
        )


if __name__ == "__main__":
    unittest.main()
