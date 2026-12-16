"""Opt-in Mac window test. Keep the mouse and keyboard idle during this test.

MOOT_TEST_SHOW=1 "$HOME/Library/Application Support/MootVoice/venv/bin/python" -I tests/test_show_live.py
"""
import asyncio
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid


HERE = Path(__file__).resolve().parent
WORKER = HERE.parent / 'worker'


@unittest.skipUnless(sys.platform == 'darwin' and os.environ.get('MOOT_TEST_SHOW') == '1',
                     'real Mac window test requires MOOT_TEST_SHOW=1')
class ShowLive(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.object(sys, 'path', [str(WORKER), *sys.path]))
        import ApplicationServices as ax
        import engine

        self.assertEqual(engine.V, WORKER)
        self.assertTrue(ax.AXIsProcessTrusted(), 'Accessibility access is required')
        self.enterContext(patch.object(engine, 'driver', None))
        self.enterContext(patch.object(engine, 'ask', side_effect=AssertionError('Unexpected provider')))
        self.enterContext(patch.object(engine, 'speak', side_effect=AssertionError('Unexpected audio')))

        temp = self.enterContext(tempfile.TemporaryDirectory(prefix='moot-show-'))
        self.name = 'Orbit' + uuid.uuid4().hex[:10]
        self.bundle = Path(temp).resolve() / (self.name + '.app')
        self.binary = self.bundle / 'Contents/MacOS' / self.name
        self.binary.parent.mkdir(parents=True)
        (self.bundle / 'Contents/Info.plist').write_bytes(plistlib.dumps(dict(
            CFBundleIdentifier='local.moot.tests.' + self.name,
            CFBundleName=self.name, CFBundleDisplayName=self.name,
            CFBundleExecutable=self.name, CFBundlePackageType='APPL',
            LSMultipleInstancesProhibited=True)))
        subprocess.run(['swiftc', '-swift-version', '6', HERE / 'ScriptedWindows.swift',
                        '-o', self.binary], check=True, timeout=45)

    async def asyncSetUp(self):
        import ApplicationServices as ax
        import AppKit
        import engine
        import quick

        self.child = await asyncio.create_subprocess_exec(
            self.binary, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
        self.addAsyncCleanup(self.stop_fixture)
        ready = await asyncio.wait_for(self.child.stdout.readline(), timeout=10)
        self.assertTrue(ready.startswith(f'READY pid={self.child.pid} '.encode()), ready)
        owner = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(self.child.pid)
        self.assertEqual(Path(owner.bundleURL().path()).resolve(), self.bundle)
        self.assertEqual(owner.localizedName(), self.name)
        self.app = ax.AXUIElementCreateApplication(self.child.pid)
        ax.AXUIElementSetMessagingTimeout(self.app, .3)
        self.windows = await self.verify_windows(minimized=True)
        # Let the helper warm up and wait for an idle desktop before dispatch.
        # Real input during any command still cancels it. Never replay a turn.
        await engine.start_driver()
        for _ in range(10):
            stamp = quick.input_stamp()
            await asyncio.sleep(.6)
            if stamp and stamp == quick.input_stamp():
                break
        else:
            self.fail('Keep the mouse and keyboard idle for this trial')

    async def stop_fixture(self):
        import engine

        try:
            if engine.driver:
                await engine.retire(engine.driver)
        finally:
            if self.child.returncode is None:
                self.child.terminate()
                try:
                    await asyncio.wait_for(self.child.wait(), timeout=3)
                except asyncio.TimeoutError:
                    self.child.kill()
                    await self.child.wait()

    async def verify_windows(self, *, minimized):
        """Read the original PID directly, independently of the driver's answer."""
        import ApplicationServices as ax

        def read(element, key):
            error, value = ax.AXUIElementCopyAttributeValue(element, key, None)
            if not error:
                return value

        for _ in range(60):
            self.assertIsNone(self.child.returncode)
            items = read(self.app, 'AXWindows') or []
            windows = {read(w, 'AXTitle'): w for w in items}
            states = {title: read(w, 'AXMinimized') for title, w in windows.items()}
            roles = {read(w, 'AXSubrole') for w in items}
            focused = read(self.app, 'AXFocusedWindow')
            if (len(items) == 2 and roles == {'AXStandardWindow'}
                    and states == {'One': True, 'Two': minimized}
                    and (minimized or (read(self.app, 'AXFrontmost') and focused == windows['Two']))):
                print(f'pid={self.child.pid} AXMinimized={states} '
                      f'focused={read(focused, "AXTitle") if focused else None}', flush=True)
                return windows
            await asyncio.sleep(.05)
        self.fail(f'Expected Two minimized={minimized} and One minimized. AX reported {states}, {roles}, '
                  f'focused={read(focused, "AXTitle") if focused else None}')

    async def exercise(self, *, spoken):
        import engine

        direct = engine.direct
        token = None

        async def scoped(action, stop, check):
            # Forward only the generated app name and its own minimize reference.
            nonlocal token
            self.assertIsNone(self.child.returncode)
            if check == 'identify':
                self.assertIn(action, [dict(name=self.name, verb=v) for v in ('focus', 'minimize')])
                result = await direct(action, stop, check)
                if action['verb'] == 'minimize' and isinstance(result, dict):
                    self.assertEqual(result['name'], self.name)
                    token = result['ref']
                return result
            if check == 'reference':
                self.assertTrue(token)
                self.assertEqual(action, dict(verb='minimize', ref=token))
                token = None
            else:
                self.assertIs(check, False)
                self.assertIn(action, ('show ' + self.name, 'open ' + self.name))
            return await direct(action, stop, check)

        events = []
        self.enterContext(patch.object(engine, 'direct', scoped))
        self.enterContext(patch.object(engine, 'emit', lambda **event: events.append(event)))
        assistant = engine.Assistant()
        assistant.voice = 'off'
        assistant.mic = spoken  # Only gates recognize(). No microphone, audio or speech model.
        self.enterContext(patch.object(assistant.screen, 'request', side_effect=AssertionError('Unexpected capture')))
        for text, expected, minimized in (
            (f'Okay, show {self.name}.', f'Focused {self.name}.', False),
            (f'Minimize {self.name}.', 'Minimized.', True),
            (f'Open {self.name}.', f'Focused {self.name}.', False),
        ):
            events.clear()
            if spoken:
                with patch.object(assistant.ear, 'decode', return_value=text):
                    await assistant.recognize(None, assistant.epoch)
            else:
                await assistant.handle(dict(op='send', text=text))
            await assistant.current
            engine.ask.assert_not_called()
            engine.speak.assert_not_called()
            assistant.screen.request.assert_not_called()
            self.assertIsNone(assistant.pending, events)
            self.assertEqual([e['answer'] for e in events if e.get('answer')], [expected], events)
            self.assertEqual(await self.verify_windows(minimized=minimized), self.windows)

    async def test_typed(self):
        await self.exercise(spoken=False)

    async def test_injected_transcript(self):
        await self.exercise(spoken=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
