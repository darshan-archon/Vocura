"""python -m unittest discover -s tests/v2s"""
import copy
import unittest

from guard import problems

GOOD = {"name": "vocura-v2s", "networks": {"default": {"internal": True}},
        "volumes": {"records": {"name": "vocura-v2s_records"}, "shared-models": {"name": "vocura_models"}},
        "services": {"web": {"ports": [{"host_ip": "127.0.0.1", "published": "6173"}]},
                     "ollama": {"volumes": [{"source": "shared-models", "read_only": True}]},
                     "api": {"environment": {"PUBLIC_LIVEKIT_URL": "ws://127.0.0.1:7890"}},
                     "voice": {"environment": {"STT_PROVIDER": "local", "SARVAM_API_KEY": ""}}}}


class GuardTests(unittest.TestCase):
    def refused(self, change):
        config = copy.deepcopy(GOOD)
        change(config)
        self.assertTrue(problems(config))

    def test_lab_config_passes(self):
        self.assertEqual(problems(GOOD), [])

    def test_demo_and_outside_access_are_refused(self):
        web, voice = (lambda c: c["services"]["web"]), (lambda c: c["services"]["voice"])
        self.refused(lambda c: c.update(name="vocura"))
        self.refused(lambda c: c["volumes"]["records"].update(name="vocura_records"))
        self.refused(lambda c: c["networks"]["default"].update(internal=False))
        self.refused(lambda c: web(c)["ports"][0].update(published="5173"))
        self.refused(lambda c: web(c)["ports"][0].update(host_ip="0.0.0.0"))
        self.refused(lambda c: c["services"]["ollama"]["volumes"][0].pop("read_only"))
        for url in ("", "ws://127.0.0.1:7880", "wss://example.com"):
            self.refused(lambda c: c["services"]["api"]["environment"].update(PUBLIC_LIVEKIT_URL=url))
        self.refused(lambda c: voice(c)["environment"].update(SARVAM_API_KEY="x"))
        self.refused(lambda c: voice(c)["environment"].update(STT_PROVIDER="hybrid"))
        self.refused(lambda c: voice(c).update(volumes=[{"type": "bind", "source": "/x", "target": "/app"}]))


if __name__ == "__main__":
    unittest.main()
