import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch
from backend.ai_client import ollama_monitoring_plan


class MonitoringPlanTests(unittest.TestCase):
    def test_paths_are_constrained_to_scanned_scripts(self):
        scripts = [{"path": "ServerScriptService.Stats", "source": ""}]
        report = {"values": [{"name": "Coins", "reason": "Track rewards", "source": "leaderstats.Coins", "scripts": [scripts[0]["path"]]}]}
        with patch("backend.ai_client._chat_text", new=AsyncMock(return_value=json.dumps(report))) as chat:
            self.assertEqual(asyncio.run(ollama_monitoring_plan(scripts)), report)
            field = chat.call_args.kwargs["format"]["properties"]["values"]["items"]["properties"]["scripts"]
            self.assertEqual(field["items"]["enum"], ["ServerScriptService.Stats"])
            self.assertEqual(field["minItems"], 1)

    def test_empty_scan_does_not_call_ai(self):
        with patch("backend.ai_client._chat_text", new=AsyncMock()) as chat:
            self.assertEqual(asyncio.run(ollama_monitoring_plan([])), {"values": []})
            chat.assert_not_called()

    def test_unknown_reference_still_rejected(self):
        report = {"values": [{"name": "Coins", "reason": "Rewards", "source": "Coins", "scripts": ["Invented"]}]}
        with patch("backend.ai_client._chat_text", new=AsyncMock(return_value=json.dumps(report))):
            with self.assertRaisesRegex(ValueError, "Invented"):
                asyncio.run(ollama_monitoring_plan([{"path": "ServerScriptService.Stats"}]))
