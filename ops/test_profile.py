from unittest import TestCase
from field_profile import suggest

class ProfileTests(TestCase):
    def test_unknown_and_insufficient_memory(self):
        for env in ({},{"docker_cpus_bytes":"unavailable"},{"logical":8,"docker_cpus_bytes":"8 14000000000"}):
            self.assertEqual(suggest(env)["profile"],"light")

    def test_windows_linux_and_override(self):
        for memory in ({"OperatingSystem":{"FreePhysicalMemory":9000000}},
                       {"memory_kib":{"MemAvailable":9000000}}):
            config=dict(memory,logical=8,docker_cpus_bytes="8 10000000000")
            self.assertEqual(suggest(config)["profile"],"trial")
            self.assertEqual(suggest(config,"light")["profile"],"light")
            self.assertEqual(suggest(config)["compose"]["MAX_ACTIVE_CALLS"],1)
