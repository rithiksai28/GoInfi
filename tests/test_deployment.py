import os
import unittest
from unittest.mock import patch

from app import app
from database import connection_options


class DeploymentTests(unittest.TestCase):
    def test_local_assets_and_template(self):
        client = app.test_client()
        self.assertEqual(client.get("/login").status_code, 200)
        for asset in ("app.css", "app.js", "chart.js", "chart.umd.min.js"):
            with client.get("/static/" + asset) as response:
                self.assertEqual(response.status_code, 200)

    def test_hosted_configuration(self):
        with patch.dict(os.environ, {"VERCEL": "1", "PRODUCTION": "0"}):
            with self.assertRaises(RuntimeError):
                connection_options()
        with patch.dict(os.environ, {"PRODUCTION": "1", "DB_HOST": "localhost"}):
            with self.assertRaises(RuntimeError):
                connection_options()

    def test_remote_tls_including_local_setup(self):
        for mode in ("1", "0"):
            with patch.dict(os.environ, {"VERCEL": "0", "PRODUCTION": mode,
                                         "DB_HOST": "database.example", "DB_SSL_CA": ""}):
                options = connection_options()
                self.assertTrue(options["ssl_verify_cert"])
                self.assertTrue(options["ssl_verify_identity"])
                for key in ("connection_timeout", "read_timeout", "write_timeout"):
                    self.assertGreater(options[key], 0)
                os.environ["DB_SSL_CA"] = "missing-ca-for-test.pem"
                with self.assertRaises(RuntimeError):
                    connection_options()
