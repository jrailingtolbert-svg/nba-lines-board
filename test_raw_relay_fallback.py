import unittest
from unittest.mock import patch, Mock
from urllib.error import HTTPError
from build_site import github_json

class RawRelayFallbackTest(unittest.TestCase):
    def test_known_public_feed_survives_api_rate_limit(self):
        denied=HTTPError("https://api.github.com/",403,"rate limit",None,None)
        raw=Mock()
        raw.geturl.return_value="https://raw.githubusercontent.com/kevbowl/odds-fetcher/main/odds/nba.json"
        raw.read.return_value=b'[{"sport_key":"basketball_nba","bookmakers":[]}]'
        with patch("build_site.http",side_effect=denied), patch("build_site.urlopen") as get:
            get.return_value.__enter__.return_value=raw
            self.assertEqual(github_json("kevbowl/odds-fetcher","odds/nba.json")[0]["sport_key"],"basketball_nba")
            with self.assertRaises(HTTPError):
                github_json("untrusted/repo","odds/nba.json")
            self.assertEqual(get.call_count,1)
            raw.read.return_value=b'[{"sport_key":"basketball_ncaab","bookmakers":[]}]'
            with self.assertRaises(ValueError):
                github_json("kevbowl/odds-fetcher","odds/nba.json")
