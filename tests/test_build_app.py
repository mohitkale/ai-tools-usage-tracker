from __future__ import annotations

import importlib.util
from pathlib import Path
import plistlib
import unittest


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "build_app.py"
SPEC = importlib.util.spec_from_file_location("build_app_script", SCRIPT_PATH)
if SPEC is None or SPEC.loader is None:  # pragma: no cover - fixed repository path
    raise RuntimeError("build script could not be loaded")
BUILD_APP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILD_APP)


class BuildAppTests(unittest.TestCase):
    def test_macos_bundle_metadata_uses_release_version(self) -> None:
        payload = plistlib.dumps(
            {
                "CFBundleIdentifier": "com.mohitkale.ai-usage-tracker",
                "CFBundleShortVersionString": "0.0.0",
            }
        )

        document = plistlib.loads(
            BUILD_APP._versioned_info_plist(payload, "0.2.0")
        )

        self.assertEqual(document["CFBundleShortVersionString"], "0.2.0")
        self.assertEqual(document["CFBundleVersion"], "0.2.0")


if __name__ == "__main__":
    unittest.main()
