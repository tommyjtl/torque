"""Credential boundaries and engine error redaction, without network requests."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock,patch

import live


class CredentialTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.path=self.root/'preview.env.local'
        self.path.write_text('MODULAR_API_KEY=fixture-not-a-real-key\n');self.path.chmod(0o600)

    def test_private_dotenv_is_read_as_data_without_shell_expansion(self):
        self.path.write_text('# comment\nMODULAR_API_KEY="fixture-not-a-real-key"\n')
        self.assertEqual(live.read_credential(self.path),'fixture-not-a-real-key')

    def test_unsafe_mode_links_duplicates_and_unsupported_fields_are_rejected(self):
        self.path.chmod(0o644)
        with self.assertRaises(live.SetupError):live.read_credential(self.path)
        self.path.chmod(0o600)
        for text in ('MODULAR_API_KEY=a\nMODULAR_API_KEY=b\n','OTHER=value\n','MODULAR_API_KEY=\n'):
            self.path.write_text(text)
            with self.assertRaises(live.SetupError):live.read_credential(self.path)
        link=self.root/'link';link.symlink_to(self.path)
        with self.assertRaises(OSError):live.read_credential(link)


class BackendTests(unittest.IsolatedAsyncioTestCase):
    async def test_error_is_redacted_and_temporary_credential_is_removed_on_close(self):
        with tempfile.TemporaryDirectory() as directory,patch.object(live,'CACHE',Path(directory)):
            backend=live.Backend('fixture-not-a-real-key',Path('/pinned'),{})
            path=backend.keyfile
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            process=Mock();process.returncode=0;process.stdout=asyncio.StreamReader()
            process.stdout.feed_data((json.dumps({'type':'worker.error','error':'failed fixture-not-a-real-key'})+'\n').encode())
            backend.process=process
            with self.assertRaisesRegex(RuntimeError,r'failed \[REDACTED\]'):
                await backend.receive()
            await backend.close()
            self.assertFalse(path.exists())


if __name__=='__main__':unittest.main()
