"""Version guard regression: only explicitly supported releases may connect."""
import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from research_service.codex_bridge import CodexError, verify_version


class VersionCompatibility(unittest.TestCase):
    def test_exact_releases_only(self):
        for version, accepted in [
            ('codex-cli 0.153.4', True),
            ('codex-cli 0.172.0', True),
            ('codex-cli 0.173.0', True),
            ('codex-cli 0.173.1', False),
            ('codex-cli 0.172.0-alpha.1', False),
            ('codex-cli 0.172.1', False),
            ('codex-cli 0.153.40', False),
            ('unknown', False),
        ]:
            with self.subTest(version=version):
                process = AsyncMock()
                process.returncode = 0
                process.communicate.return_value = (version.encode(), b'')
                with patch('research_service.codex_bridge.asyncio.create_subprocess_exec', return_value=process):
                    if accepted:
                        asyncio.run(verify_version('test-codex'))
                    else:
                        with self.assertRaisesRegex(CodexError, 'codex_version_unverified'):
                            asyncio.run(verify_version('test-codex'))


if __name__ == '__main__':
    unittest.main()
