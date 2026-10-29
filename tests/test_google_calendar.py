# Created by 11Hopem
# Copyright (c) 2026 11Hopem. All rights reserved.
# Licensed under 11Hopem Proprietary License.

import unittest
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.google_calendar_client import GoogleCalendarClient, GOOGLE_API_AVAILABLE


class TestGoogleCalendarClient(unittest.TestCase):
    def setUp(self):
        self.creds_path = PROJECT_ROOT / "config" / "test_credentials.json"
        self.token_path = PROJECT_ROOT / "data" / "test_token.json"
        self.client = GoogleCalendarClient(self.creds_path, self.token_path)

    def test_library_available(self):
        """Verify Google API library is installed and importable."""
        self.assertTrue(GOOGLE_API_AVAILABLE)

    def test_unauthenticated_status(self):
        """Verify unauthenticated client returns False when token file does not exist."""
        self.assertFalse(self.client.is_authenticated())

    def test_missing_credentials_handling(self):
        """Verify helpful error raised when credentials file is missing."""
        with self.assertRaises(FileNotFoundError):
            self.client.authenticate(interactive=True)


if __name__ == "__main__":
    unittest.main()
