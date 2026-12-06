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


if __name__ == "__main__":
    unittest.main()
