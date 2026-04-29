import unittest

from interface_layer.runtime.xhs_runtime_adapter import build_attach_settings


class RuntimeAdapterSafetyTests(unittest.TestCase):
    def test_session_profile_overrides_caller_attach_settings(self) -> None:
        settings = build_attach_settings(
            {
                "user_data_dir": "C:/unsafe/shared-profile",
                "cdp_url": "http://127.0.0.1:9222",
            },
            "C:/isolated/sess_1",
        )

        self.assertEqual(settings["user_data_dir"], "C:/isolated/sess_1")
        self.assertEqual(settings["cdp_url"], "http://127.0.0.1:9222")


if __name__ == "__main__":
    unittest.main()
