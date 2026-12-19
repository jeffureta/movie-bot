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

    def test_nordvpn_socks_and_verify_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_config(base_dir=Path(tmp), env={})
            self.assertIsNone(cfg.nordvpn_socks_user)
            self.assertIsNone(cfg.nordvpn_socks_pass)
            self.assertEqual(cfg.nordvpn_socks_hosts, ())
            self.assertEqual(cfg.verify_ttl_hours, 6)
            self.assertEqual(cfg.verify_max_countries, 5)
            self.assertEqual(cfg.verify_timeout_seconds, 10)
            self.assertFalse(cfg.has_nordvpn_socks_credentials)

            safe = cfg.to_safe_dict()
            self.assertFalse(safe["has_nordvpn_socks_credentials"])
            self.assertEqual(safe["verify_ttl_hours"], 6)
            self.assertEqual(safe["verify_max_countries"], 5)
            self.assertEqual(safe["verify_timeout_seconds"], 10)

    def test_nordvpn_socks_credentials_and_safe_dict(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_config(
                base_dir=Path(tmp),
                env={
                    "NORDVPN_SOCKS_USER": "nord_user_secret",
                    "NORDVPN_SOCKS_PASS": "nord_pass_secret",
                    "MOVIEBOT_NORDVPN_SOCKS_HOSTS": "us=us.socks.nordhold.net, gb=uk.socks.nordhold.net",
                    "MOVIEBOT_VERIFY_TTL_HOURS": "12",
                    "MOVIEBOT_VERIFY_MAX_COUNTRIES": "8",
                    "MOVIEBOT_VERIFY_TIMEOUT_SECONDS": "20",
                },
            )
            self.assertEqual(cfg.nordvpn_socks_user, "nord_user_secret")
            self.assertEqual(cfg.nordvpn_socks_pass, "nord_pass_secret")
            self.assertTrue(cfg.has_nordvpn_socks_credentials)
            self.assertEqual(
                cfg.nordvpn_socks_hosts,
                (("US", "us.socks.nordhold.net"), ("GB", "uk.socks.nordhold.net")),
            )
            self.assertEqual(cfg.verify_ttl_hours, 12)
            self.assertEqual(cfg.verify_max_countries, 8)
            self.assertEqual(cfg.verify_timeout_seconds, 20)

            safe = cfg.to_safe_dict()
            serialized = json.dumps(safe)
            self.assertNotIn("nord_user_secret", serialized)
            self.assertNotIn("nord_pass_secret", serialized)
            self.assertTrue(safe["has_nordvpn_socks_credentials"])

    def test_nordvpn_socks_hosts_json_dict_and_placeholder_creds(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_config(
                base_dir=Path(tmp),
                env={
                    "NORDVPN_SOCKS_USER": "your_nordvpn_user_here",
                    "NORDVPN_SOCKS_PASS": "real_pass",
                    "MOVIEBOT_NORDVPN_SOCKS_HOSTS": '{"jp": "jp.socks.nordhold.net", "de": "de.socks.nordhold.net"}',
                },
            )
            self.assertIsNone(cfg.nordvpn_socks_user)
            self.assertEqual(cfg.nordvpn_socks_pass, "real_pass")
            self.assertFalse(cfg.has_nordvpn_socks_credentials)
            self.assertEqual(
                cfg.nordvpn_socks_hosts,
                (("JP", "jp.socks.nordhold.net"), ("DE", "de.socks.nordhold.net")),
            )

    def test_home_region_default_and_overrides(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg_default = load_config(base_dir=base, env={})
            self.assertEqual(cfg_default.home_region, "PH")
            self.assertEqual(cfg_default.to_safe_dict()["home_region"], "PH")

            data_dir = base / "data"
            data_dir.mkdir(parents=True)
            (data_dir / "config.json").write_text(
                json.dumps({"home_region": "sg"}),
                encoding="utf-8",
            )
            cfg_json = load_config(base_dir=base, env={})
            self.assertEqual(cfg_json.home_region, "SG")

            cfg_env = load_config(base_dir=base, env={"MOVIEBOT_HOME_REGION": " us "})
            self.assertEqual(cfg_env.home_region, "US")


if __name__ == "__main__":
    unittest.main()
