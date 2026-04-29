import os
import unittest
from unittest.mock import patch

from interface_layer.runtime.factory import build_runtime
from interface_layer.runtime.xhs_runtime_adapter import build_attach_settings


class RuntimeAdapterSafetyTests(unittest.TestCase):
    def test_runtime_factory_defaults_to_original_adapter(self) -> None:
        previous = os.environ.pop("XHS_INTERFACE_RUNTIME", None)
        try:
            with patch("interface_layer.runtime.xhs_runtime_adapter.XhsRuntimeAdapter") as adapter:
                build_runtime()
            adapter.assert_called_once()
        finally:
            if previous is not None:
                os.environ["XHS_INTERFACE_RUNTIME"] = previous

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
