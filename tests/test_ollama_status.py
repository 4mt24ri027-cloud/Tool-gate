"""/api/ollama/status reports whether the terminal Ollama is reachable. Read-only; needs a login."""
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import db


class OllamaStatus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, {"TOOLGATE_DB": ":memory:"}):
            from app import main
        cls.main = main
        cls.c = TestClient(main.app)

    def setUp(self):
        con = db.connect()
        db.seed(con)
        self.addCleanup(con.close)
        patched = patch.object(self.main, "con", con)
        patched.start()
        self.addCleanup(patched.stop)
        r = self.c.post("/api/login", json={"username": "alice", "password": "alice123"})
        self.headers = {"Authorization": "Bearer " + r.json()["token"]}

    def status(self):
        return self.c.get("/api/ollama/status", headers=self.headers).json()

    def test_requires_login(self):
        self.assertEqual(self.c.get("/api/ollama/status").status_code, 401)

    def test_offline(self):
        with patch.object(self.main.ollama_adapter, "list_models", side_effect=RuntimeError("Cannot connect")):
            d = self.status()
        self.assertFalse(d["reachable"])
        self.assertIn("ollama serve", d["hint"])

    def test_default_model_missing(self):
        with patch.object(self.main.ollama_adapter, "list_models", return_value=["other:1b"]):
            d = self.status()
        self.assertTrue(d["reachable"])
        self.assertFalse(d["default_available"])
        self.assertIn("ollama pull", d["hint"])

    def test_ready(self):
        default = self.main.ollama_adapter.DEFAULT_MODEL
        with patch.object(self.main.ollama_adapter, "list_models", return_value=[default]):
            d = self.status()
        self.assertEqual((d["reachable"], d["default_available"], d["hint"]), (True, True, None))


if __name__ == "__main__":
    unittest.main()
