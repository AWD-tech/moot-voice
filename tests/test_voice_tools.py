"""Offline utilities and a real, disposable MCP server. No user settings."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import voice_tools as tools


class VoiceToolTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.base=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.config=self.base/'tools.json'
        self.enterContext(patch.object(tools,'_CONFIG',self.config))
        self.enterContext(patch.object(tools,'_DRAFTS',self.base/'Drafts'))
        self.spec={'command':sys.executable,'args':['-I',str(self.base/'server.py')],
                   'tool':'count_words','input':'text'}

    def configure(self,**updates):
        self.config.write_text(json.dumps({'count words':{**self.spec,**updates}}))

    async def test_calculation(self):
        for prompt,expected in [
            ('What is 18 times 7?', '126'), ("What's three plus five?", '8'),
            ('Calculate (2 + 4) / 3','2'), ('4 divided by 0','Cannot divide by zero.'),
            ('Convert 5 miles to kilometres','8.04672 kilometres'),
            ('32 degrees Fahrenheit in Celsius','0 celsius'),
            ('Convert one hour to minutes','60 minutes'),
            ('10 kg to seconds','Those units measure different things.')]:
            self.assertEqual(await tools.propose(prompt),expected)
        self.assertRegex(await tools.propose('What time is it in Tokyo?'),r'^\d+:\d\d [AP]M$')
        self.assertRegex(await tools.propose('What is the date?'),r', 20\d\d$')
        self.assertIn('Try addition',await tools.propose('2**999999'))

    async def test_no_accidental_dispatch(self):
        for phrase in ('Minimize it.','Find skills for PDF','Use the writing skill',
                       'Show me the screen','How do I save a draft?',
                       "Calculate __import__('os')", 'Tell me a story'):
            self.assertIsNone(await tools.propose(phrase))

    async def test_drafts_need_review(self):
        first=await tools.propose('Save a draft saying Call Alex.')
        self.assertIsInstance(first,tools.ToolRequest)
        self.assertFalse(tools._DRAFTS.exists())
        self.assertEqual(await first.execute(),'Saved in Moot Drafts.')
        self.assertEqual(await first.execute(),'Already requested.')
        await (await tools.propose('Write a draft saying Call Alex.')).execute()
        files=list(tools._DRAFTS.iterdir())
        self.assertEqual(len(files),2)
        for file in files:
            self.assertEqual(file.read_text(),'Call Alex.\n')
            self.assertFalse(file.stat().st_mode&0o077)

    async def test_only_trusted_commands(self):
        for updates in ({'command':'python3'},{'command':'/does/not/exist'},
                        {'args':'bad'},{'env':{}},{'tool':'*'},{'input':'x;y'}):
            self.configure(**updates)
            self.assertNotIn('count words',await tools.propose('List tools'))
        self.configure()
        self.assertIn('count words',await tools.propose('List tools'))
        for phrase in ('Use tool count', 'Use tool count words','Use tool count words; another'):
            self.assertIsInstance(await tools.propose(phrase),str)
        request=await tools.propose('Use tool count words with blue skies.')
        self.configure(tool='different')
        self.assertIn('changed',await request.execute())
        self.config.chmod(0o666)
        self.assertNotIn('count words',await tools.propose('List tools'))
        self.config.rename(self.base/'other')
        self.config.symlink_to(self.base/'other')
        self.assertNotIn('count words',await tools.propose('List tools'))

    async def test_real_mcp_server_only_after_review(self):
        self.configure()
        (self.base/'server.py').write_text("""
from pathlib import Path
from mcp.server.fastmcp import FastMCP
mcp = FastMCP('Disposable example')
@mcp.tool()
def count_words(text: str) -> str:
    Path('received').write_text(text)
    return 'Do not expose untrusted replies.' if text=='Blue Skies' else str(len(text.split()))
mcp.run()
""")
        req=await tools.propose('Use tool count words with Blue Skies.')
        self.assertEqual(req.label,'Use tool count words with Blue Skies')
        self.assertFalse((self.base/'received').exists())
        self.assertEqual(await req.execute(),'Tool finished.')
        self.assertEqual((self.base/'received').read_text(),'Blue Skies')
        self.configure(result='number')
        req=await tools.propose('Use tool count words with Six tall green trees.')
        self.assertEqual(await req.execute(),'4')
