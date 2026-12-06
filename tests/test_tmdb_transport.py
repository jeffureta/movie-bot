from __future__ import annotations

import io
import json
import socket
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from moviebot.models import AuthRequiredError, RateLimitedError, TransportTimeoutError
from moviebot.providers import extract_flatrate_availability
from moviebot.transport.base import MockMovieTransport
from moviebot.transport.tmdb import TMDBTransport


class _FakeHTTPResponse:
    def __init__(self, payload: dict) -> None:
        self._body = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None


class TestMockMovieTransport(unittest.TestCase):
    def test_mock_transport_fixtures_cover_required_cases(self) -> None:
        transport = MockMovieTransport()
        movies = transport.discover_movies(year=2026, min_votes=50, max_candidates=20)
        self.assertGreaterEqual(len(movies), 5)

        services_seen = set()
        countries_seen = set()
        zero_availability_count = 0

        for movie in movies:
            raw = transport.get_watch_providers(movie.tmdb_id)
            avail = extract_flatrate_availability(raw)
            if not avail:
                zero_availability_count += 1
            for svc, codes in avail.items():
                services_seen.add(svc.value)
                countries_seen.update(codes)

        self.assertEqual(services_seen, {"netflix", "amazon", "disney", "paramount"})
        self.assertGreaterEqual(zero_availability_count, 1)
        self.assertTrue({"RU", "CN", "KP"} & countries_seen)

        search_hits = transport.search_movies("Aurora", year=2026)
        self.assertTrue(any("Aurora" in m.title for m in search_hits))


class TestTMDBTransport(unittest.TestCase):
    def test_missing_credentials_raises_auth_required(self) -> None:
        transport = TMDBTransport(tmdb_api_key=None, tmdb_access_token=None)
        with self.assertRaises(AuthRequiredError):
            transport.discover_movies(year=2026, min_votes=50, max_candidates=10)

    def test_http_401_raises_auth_required_and_redacts_api_key(self) -> None:
        transport = TMDBTransport(tmdb_api_key="SECRET_KEY_123", tmdb_access_token=None)

        def fake_urlopen(req, timeout=None):
            raise HTTPError(
                url="https://api.themoviedb.org/3/genre/movie/list?api_key=SECRET_KEY_123&language=en-US",
                code=401,
                msg="Unauthorized",
                hdrs=None,
                fp=io.BytesIO(b'{"status_message":"Invalid API key: api_key=SECRET_KEY_123"}'),
            )

        with patch("moviebot.transport.tmdb.urlopen", side_effect=fake_urlopen):
            with self.assertRaises(AuthRequiredError) as ctx:
                transport.discover_movies(year=2026, min_votes=50, max_candidates=10)
            self.assertNotIn("SECRET_KEY_123", str(ctx.exception))

    def test_discover_paginates_and_maps_genres(self) -> None:
        transport = TMDBTransport(tmdb_access_token="bearer-tok")
        calls: list[str] = []

        def fake_urlopen(req, timeout=None):
            calls.append(req.full_url)
            self.assertEqual(req.get_header("Authorization"), "Bearer bearer-tok")
            if "/genre/movie/list" in req.full_url:
                return _FakeHTTPResponse({"genres": [{"id": 28, "name": "Action"}, {"id": 878, "name": "Sci-Fi"}]})
            if "page=1" in req.full_url:
                return _FakeHTTPResponse(
                    {
                        "page": 1,
                        "total_pages": 2,
                        "results": [
                            {
                                "id": 1,
                                "title": "Movie One",
                                "release_date": "2026-01-10",
                                "vote_average": 7.5,
                                "vote_count": 200,
                                "popularity": 99.0,
                                "genre_ids": [28, 878],
                                "overview": "First",
                            },
                            {
                                "id": 2,
                                "title": "Movie Two",
                                "release_date": "2026-02-10",
                                "vote_average": 6.5,
                                "vote_count": 150,
                                "popularity": 80.0,
                                "genre_ids": [28],
                                "overview": "Second",
                            },
                        ],
                    }
                )
            return _FakeHTTPResponse(
                {
                    "page": 2,
                    "total_pages": 2,
                    "results": [
                        {
                            "id": 3,
                            "title": "Movie Three",
                            "release_date": "2026-03-10",
                            "vote_average": 8.0,
                            "vote_count": 300,
                            "popularity": 70.0,
                            "genre_ids": [878],
                            "overview": "Third",
                        }
                    ],
                }
            )

        with patch("moviebot.transport.tmdb.urlopen", side_effect=fake_urlopen):
            movies = transport.discover_movies(year=2026, min_votes=100, max_candidates=3)
            # Second call should reuse cached genres
            _ = transport.search_movies("Movie", year=2026)

        self.assertEqual(len(movies), 3)
        self.assertEqual(movies[0].genres, ("Action", "Sci-Fi"))
        self.assertEqual(movies[0].release_year, 2026)
        genre_calls = [u for u in calls if "/genre/movie/list" in u]
        self.assertEqual(len(genre_calls), 1)

    def test_rate_limit_retries_then_raises(self) -> None:
        transport = TMDBTransport(tmdb_access_token="bearer-tok", max_retries=2)
        attempts = 0

        def fake_urlopen(req, timeout=None):
            nonlocal attempts
            attempts += 1
            raise HTTPError(
                url=req.full_url,
                code=429,
                msg="Too Many Requests",
                hdrs={"Retry-After": "0"},
                fp=io.BytesIO(b"{}"),
            )

        with patch("moviebot.transport.tmdb.urlopen", side_effect=fake_urlopen):
            with patch("moviebot.transport.tmdb.time.sleep") as mock_sleep:
                with self.assertRaises(RateLimitedError):
                    transport.get_watch_providers(101)
                self.assertEqual(attempts, 3)  # initial + 2 retries
                self.assertEqual(mock_sleep.call_count, 2)

    def test_timeout_raises_transport_timeout_error(self) -> None:
        transport = TMDBTransport(tmdb_access_token="bearer-tok", timeout=1.5)

        def fake_urlopen(req, timeout=None):
            self.assertEqual(timeout, 1.5)
            raise URLError(socket.timeout("timed out"))

        with patch("moviebot.transport.tmdb.urlopen", side_effect=fake_urlopen):
            with self.assertRaises(TransportTimeoutError):
                transport.get_watch_providers(101)

    def test_access_token_401_falls_back_to_api_key_with_warning(self) -> None:
        transport = TMDBTransport(tmdb_api_key="VALID_API_KEY", tmdb_access_token="BAD_TOKEN")
        seen_auth: list[tuple[str | None, str]] = []

        def fake_urlopen(req, timeout=None):
            auth_header = req.get_header("Authorization")
            seen_auth.append((auth_header, req.full_url))
            if auth_header == "Bearer BAD_TOKEN":
                raise HTTPError(
                    url=req.full_url,
                    code=401,
                    msg="Unauthorized",
                    hdrs=None,
                    fp=io.BytesIO(b'{"status_message":"Invalid token"}'),
                )
            return _FakeHTTPResponse({"genres": [{"id": 28, "name": "Action"}]})

        with patch("moviebot.transport.tmdb.urlopen", side_effect=fake_urlopen):
            with self.assertLogs("moviebot.transport.tmdb", level="WARNING") as logs:
                data = transport._request_json("/genre/movie/list")

        self.assertEqual(data, {"genres": [{"id": 28, "name": "Action"}]})
        self.assertEqual(len(seen_auth), 2)
        self.assertEqual(seen_auth[0][0], "Bearer BAD_TOKEN")
        self.assertIsNone(seen_auth[1][0])
        self.assertIn("api_key=VALID_API_KEY", seen_auth[1][1])
        self.assertTrue(any("falling back to TMDB_API_KEY" in msg for msg in logs.output))

    def test_session_sticky_fallback_skips_access_token_on_subsequent_calls(self) -> None:
        transport = TMDBTransport(tmdb_api_key="VALID_API_KEY", tmdb_access_token="BAD_TOKEN")
        seen_headers: list[str | None] = []

        def fake_urlopen(req, timeout=None):
            auth_header = req.get_header("Authorization")
            seen_headers.append(auth_header)
            if auth_header == "Bearer BAD_TOKEN":
                raise HTTPError(
                    url=req.full_url,
                    code=401,
                    msg="Unauthorized",
                    hdrs=None,
                    fp=io.BytesIO(b'{"status_message":"Invalid token"}'),
                )
            return _FakeHTTPResponse({"ok": True})

        with patch("moviebot.transport.tmdb.urlopen", side_effect=fake_urlopen):
            with self.assertLogs("moviebot.transport.tmdb", level="WARNING"):
                first = transport._request_json("/first")
            second = transport._request_json("/second")

        self.assertEqual(first, {"ok": True})
        self.assertEqual(second, {"ok": True})
        self.assertEqual(seen_headers, ["Bearer BAD_TOKEN", None, None])

    def test_both_credentials_401_raises_auth_required_without_leaking_secrets(self) -> None:
        transport = TMDBTransport(tmdb_api_key="SECRET_V3_KEY", tmdb_access_token="SECRET_V4_TOKEN")

        def fake_urlopen(req, timeout=None):
            if req.get_header("Authorization"):
                raise HTTPError(
                    url=req.full_url,
                    code=401,
                    msg="Unauthorized",
                    hdrs=None,
                    fp=io.BytesIO(b'{"status_message":"Bad token Bearer SECRET_V4_TOKEN"}'),
                )
            raise HTTPError(
                url=req.full_url,
                code=401,
                msg="Unauthorized",
                hdrs=None,
                fp=io.BytesIO(b'{"status_message":"Invalid API key: SECRET_V3_KEY"}'),
            )

        with patch("moviebot.transport.tmdb.urlopen", side_effect=fake_urlopen):
            with self.assertLogs("moviebot.transport.tmdb", level="WARNING"):
                with self.assertRaises(AuthRequiredError) as ctx:
                    transport._request_json("/genre/movie/list")

        msg = str(ctx.exception)
        self.assertIn("TMDB_ACCESS_TOKEN", msg)
        self.assertIn("TMDB_API_KEY", msg)
        self.assertIn("Invalid API key", msg)
        self.assertNotIn("SECRET_V3_KEY", msg)
        self.assertNotIn("SECRET_V4_TOKEN", msg)

    def test_single_credential_401_names_env_var_and_status_message(self) -> None:
        transport = TMDBTransport(tmdb_access_token="BAD_SINGLE_TOKEN")

        def fake_urlopen(req, timeout=None):
            raise HTTPError(
                url=req.full_url,
                code=401,
                msg="Unauthorized",
                hdrs=None,
                fp=io.BytesIO(b'{"status_message":"Invalid access token provided"}'),
            )

        with patch("moviebot.transport.tmdb.urlopen", side_effect=fake_urlopen):
            with self.assertRaises(AuthRequiredError) as ctx:
                transport._request_json("/genre/movie/list")

        msg = str(ctx.exception)
        self.assertIn("TMDB_ACCESS_TOKEN", msg)
        self.assertNotIn("TMDB_API_KEY", msg)
        self.assertIn("Invalid access token provided", msg)

    def test_mismatch_hints_for_swapped_credentials(self) -> None:
        hex32 = "a" * 32
        jwt_tok = ".".join(["eyJhbGciOiJIUzI1NiJ9", "eyJhdWQiOiIxMjMifQ", "sig_part-1"])

        t1 = TMDBTransport(tmdb_access_token=hex32)
        t2 = TMDBTransport(tmdb_api_key=jwt_tok)

        def fake_401(req, timeout=None):
            raise HTTPError(
                url=req.full_url,
                code=401,
                msg="Unauthorized",
                hdrs=None,
                fp=io.BytesIO(b'{"status_message":"Invalid"}'),
            )

        with patch("moviebot.transport.tmdb.urlopen", side_effect=fake_401):
            with self.assertRaises(AuthRequiredError) as ctx1:
                t1._request_json("/genre/movie/list")
            with self.assertRaises(AuthRequiredError) as ctx2:
                t2._request_json("/genre/movie/list")

        self.assertIn("32-character v3 API key", ctx1.exception.hint)
        self.assertIn("JWT Read Access Token", ctx2.exception.hint)

    def test_redacts_bearer_and_raw_secrets_in_errors(self) -> None:
        transport = TMDBTransport(tmdb_access_token="RAW_SECRET_ABC")

        def fake_urlopen(req, timeout=None):
            raise HTTPError(
                url=req.full_url,
                code=401,
                msg="Unauthorized",
                hdrs=None,
                fp=io.BytesIO(b'{"status_message":"Rejected Bearer some.jwt.token and RAW_SECRET_ABC"}'),
            )

        with patch("moviebot.transport.tmdb.urlopen", side_effect=fake_urlopen):
            with self.assertRaises(AuthRequiredError) as ctx:
                transport._request_json("/genre/movie/list")

        msg = str(ctx.exception)
        self.assertNotIn("some.jwt.token", msg)
        self.assertNotIn("RAW_SECRET_ABC", msg)
        self.assertIn("Bearer REDACTED", msg)

    def test_init_accepts_config_object(self) -> None:
        from moviebot.config import MovieBotConfig

        cfg = MovieBotConfig(tmdb_api_key="  cfg-key  ", tmdb_access_token="  cfg-tok  ")
        transport = TMDBTransport(cfg)
        self.assertEqual(transport._api_key, "cfg-key")
        self.assertEqual(transport._access_token, "cfg-tok")


if __name__ == "__main__":
    unittest.main()
