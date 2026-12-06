import json
import tempfile
import unittest
from pathlib import Path

from moviebot.config import MovieBotConfig, load_config


class TestConfig(unittest.TestCase):
    def test_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = load_config(base_dir=base, env={})
            self.assertIsInstance(cfg, MovieBotConfig)
            self.assertEqual(cfg.transport_mode, "tmdb")
            self.assertEqual(cfg.db_path, str(base / "data" / "moviebot.db"))
            self.assertEqual(cfg.cache_ttl_hours, 24)
            self.assertEqual(cfg.min_votes, 20)
            self.assertEqual(cfg.max_candidates, 100)
            self.assertEqual(cfg.timeout_seconds, 15)
            self.assertFalse(cfg.has_tmdb_credentials)

    def test_precedence_config_json_dotenv_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            data_dir = base / "data"
            data_dir.mkdir(parents=True)
            (data_dir / "config.json").write_text(
                json.dumps(
                    {
                        "tmdb_access_token": "from_json",
                        "tmdb_api_key": "key_from_json",
                        "transport_mode": "fixture",
                        "cache_ttl_hours": 12,
                        "min_votes": 50,
                        "priority_countries": ["US", "JP"],
                    }
                ),
                encoding="utf-8",
            )
            (base / ".env").write_text(
                "\n".join(
                    [
                        "# comment",
                        "TMDB_ACCESS_TOKEN=from_dotenv",
                        "MOVIEBOT_MIN_VOTES=30",
                        "MOVIEBOT_PRIORITY_COUNTRIES=GB,CA",
                    ]
                ),
                encoding="utf-8",
            )
            env = {
                "TMDB_ACCESS_TOKEN": "from_env",
                "MOVIEBOT_MAX_CANDIDATES": "42",
                "MOVIEBOT_TIMEOUT_SECONDS": "25",
            }
            cfg = load_config(base_dir=base, env=env)
            self.assertEqual(cfg.tmdb_access_token, "from_env")
            self.assertEqual(cfg.tmdb_api_key, "key_from_json")
            self.assertEqual(cfg.transport_mode, "fixture")
            self.assertEqual(cfg.cache_ttl_hours, 12)
            self.assertEqual(cfg.min_votes, 30)
            self.assertEqual(cfg.max_candidates, 42)
            self.assertEqual(cfg.timeout_seconds, 25)
            self.assertEqual(cfg.priority_countries, ("GB", "CA"))
            self.assertTrue(cfg.has_tmdb_credentials)

    def test_to_safe_dict_redacts_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = load_config(
                base_dir=base,
                env={
                    "TMDB_ACCESS_TOKEN": "super_secret_token_123",
                    "TMDB_API_KEY": "super_secret_key_456",
                },
            )
            safe = cfg.to_safe_dict()
            serialized = json.dumps(safe)
            self.assertNotIn("super_secret_token_123", serialized)
            self.assertNotIn("super_secret_key_456", serialized)
            self.assertTrue(safe["has_tmdb_credentials"])

    def test_placeholder_tmdb_access_token_normalizes_to_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / ".env").write_text(
                "TMDB_ACCESS_TOKEN=your_tmdb_read_access_token_here\n",
                encoding="utf-8",
            )
            cfg = load_config(base_dir=base, env={})
            self.assertIsNone(cfg.tmdb_access_token)
            self.assertFalse(cfg.has_tmdb_credentials)

    def test_placeholder_access_token_preserves_real_api_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = load_config(
                base_dir=base,
                env={
                    "TMDB_ACCESS_TOKEN": "your_tmdb_read_access_token_here",
                    "TMDB_API_KEY": "real_api_key_123",
                },
            )
            self.assertIsNone(cfg.tmdb_access_token)
            self.assertEqual(cfg.tmdb_api_key, "real_api_key_123")
            self.assertTrue(cfg.has_tmdb_credentials)

    def test_credential_whitespace_is_stripped(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = load_config(
                base_dir=base,
                env={
                    "TMDB_ACCESS_TOKEN": "  my_token_123 \n",
                    "TMDB_API_KEY": "\t my_key_456  ",
                },
            )
            self.assertEqual(cfg.tmdb_access_token, "my_token_123")
            self.assertEqual(cfg.tmdb_api_key, "my_key_456")

    def test_placeholder_in_env_clears_earlier_credential(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            data_dir = base / "data"
            data_dir.mkdir(parents=True)
            (data_dir / "config.json").write_text(
                json.dumps({"tmdb_access_token": "from_json"}),
                encoding="utf-8",
            )
            cfg = load_config(
                base_dir=base,
                env={"TMDB_ACCESS_TOKEN": "changeme"},
            )
            self.assertIsNone(cfg.tmdb_access_token)
            self.assertFalse(cfg.has_tmdb_credentials)


if __name__ == "__main__":
    unittest.main()
