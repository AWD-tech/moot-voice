"""Local app discovery with invented names and temporary app bundles."""
from pathlib import Path
import plistlib
import tempfile
import unittest
from unittest.mock import Mock, patch

import app_names
import quick
import steps
from window_commands import window_command


def browser_bundle(root, name="Google Chrome", short="Chrome", schemes=("http","https")):
    path = root/(name+".app")
    (path/'Contents').mkdir(parents=True)
    (path/'Contents/Info.plist').write_bytes(plistlib.dumps({
        'CFBundleName':short, 'CFBundleDisplayName':name,
        'CFBundleIdentifier':'org.moot.tests.'+app_names.key(name),
        'CFBundleURLTypes':[{'CFBundleURLSchemes':[scheme]} for scheme in schemes],
    }))
    return path


class AppNameTests(unittest.TestCase):
    def resolve(self,spoken,*names):
        return app_names.matches(spoken,names,lambda name:[name])

    def test_word_boundaries_punctuation_numbers_and_accents(self):
        for spoken,name in [('Free Milk','FreeMilk'),('Free-Milk','FreeMilk'),
                            ('Q V C','QVC'),('One Password','1Password'),('T three Code','T3 Code'),
                            ('Peter’s Notes','PetersNotes'),('Draft plus plus','Draft++'),
                            ('Cafe Tools','CaféTools'),('メモ 帳','メモ帳'),('Audio and Video','Audio & Video')]:
            self.assertEqual(self.resolve(spoken,name),[name])
        self.assertEqual(self.resolve('Draft','Draft++'),[])
        self.assertEqual(self.resolve('Mail','Email','Other Mail'),[])
        self.assertEqual(self.resolve(' ','!'),[])

    def test_ambiguity_and_precedence(self):
        self.assertEqual(self.resolve('Free Milk','FreeMilk','Free-Milk'),['FreeMilk','Free-Milk'])
        self.assertEqual(self.resolve('Free Milk','FreeMilk','Free Milk'),['Free Milk'])
        with patch.object(quick,'running_apps',return_value=[object(),object()]):
            result=quick.WindowReference().identify({'verb':'minimize','name':'Free Milk'})
            self.assertIn('More than one',result)

    def test_discover_nested_bundles_and_refresh(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            app=root/'Tools'/'SampleWriter.app'
            self.assertEqual(app_names.installed('Sample Writer',[root]),[])
            (app/'Contents'/'Helper.app').mkdir(parents=True)
            self.assertEqual(app_names.installed('Sample Writer',[root]),[app])
            self.assertFalse(app_names.installed('Helper',[root]))
            with patch.object(app_names,'bundle_labels',return_value=('SampleWriter','Écrire')):
                self.assertEqual(app_names.installed('Ecrire',[root]),[app])

    def test_closed_app_is_not_missing_or_launched(self):
        with patch.object(quick,'running_apps',return_value=[]), patch.object(
                app_names,'installed',return_value=[Path('/Applications/SampleWriter.app')]):
            self.assertEqual(quick.WindowReference().identify(
                {'verb':'minimize','name':'Sample Writer'}),'SampleWriter isn’t running.')

    def test_browser_description_uses_bundle_names_not_substrings(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            chrome=browser_bundle(root)
            other=browser_bundle(root,'Orbit','Orbit')
            browser=browser_bundle(root,'Sample Browser','Sample Browser')
            browser_bundle(root,'Chrome Canary','Chrome Canary')
            browser_bundle(root,'Editor','Editor',('https',))
            for phrase in ('Chrome browser','google chrome web browser','Chrome','Google Chrome'):
                self.assertEqual(app_names.installed(phrase,[root]),[chrome],phrase)
            self.assertEqual(app_names.installed('Orbit browser',[root]),[other])
            self.assertEqual(app_names.installed('Sample web browser',[root]),[browser])
            for phrase in ('browser','web browser','Chrom browser','Editor browser','Google browser'):
                self.assertEqual(app_names.installed(phrase,[root]),[],phrase)
            real=browser_bundle(root,'Chrome Browser','Chrome Browser',())
            self.assertEqual(app_names.installed('Chrome Browser',[root]),[real])

    def test_matching_browser_aliases_do_not_silently_pick_a_channel(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            copies=[browser_bundle(root,name) for name in ('Google Chrome','Other Chrome')]
            self.assertCountEqual(app_names.installed('Chrome browser',[root]),copies)

    def test_commands_and_sequences(self):
        self.assertEqual(window_command('minimize the Free Milk app'),('minimize','Free Milk'))
        self.assertEqual(steps.plan('Switch to Free Milk then minimize it then restore FreeMilk'),
                         ['switch to Free Milk','minimize window','restore FreeMilk'])
        app=Mock()
        app.localizedName.return_value='FreeMilk'
        self.assertTrue(steps._Mac(Mock(),lambda:False)._matches(app,'Free Milk'))


class QueryTests(unittest.IsolatedAsyncioTestCase):
    async def test_minimize_chrome_browser_reaches_verified_window(self):
        import engine
        import AppKit
        with tempfile.TemporaryDirectory() as folder:
            chrome=browser_bundle(Path(folder))
            owner=Mock()
            owner.localizedName.return_value='Google Chrome'
            owner.bundleURL.return_value=AppKit.NSURL.fileURLWithPath_(str(chrome))
            owner.processIdentifier.return_value=98765
            owner.activationPolicy.return_value=0
            owner.isTerminated.return_value=False
            events=[]
            target=quick.WindowReference()
            sent=[]
            async def route(request, stop, check):
                if check=='identify':
                    return target.identify(request)
                sent.append((check,request))
                return 'Minimized.'
            fake=Mock()
            fake.NSWorkspace.sharedWorkspace.return_value.runningApplications.return_value=[owner]
            a=engine.Assistant()
            a.voice='off'
            with (patch.object(AppKit,'NSWorkspace',fake.NSWorkspace),
                  patch.object(quick,'ready',return_value=True),
                  patch.object(quick,'ax'), patch.object(quick,'choose_window',return_value='win'),
                  patch.object(quick,'context',return_value=('win','identity')),
                  patch.object(quick,'missing_app',return_value='No match.'),
                  patch.object(engine,'direct',side_effect=route),
                  patch.object(engine,'ask') as provider,
                  patch.object(engine,'emit',side_effect=lambda **ev:events.append(ev))):
                for phrase in ('minimize chrome browser','Minimize the Google Chrome browser window.'):
                    await a.handle(dict(op='send',text=phrase))
                    await a.current
                    self.assertEqual([e['answer'] for e in events if e.get('answer')],['Minimized.'])
                    self.assertEqual(sent,[('reference',{'ref':target.saved[0],'verb':'minimize'})])
                    sent.clear()
                    events.clear()
                provider.assert_not_called()

    async def test_local_question_and_follow_up(self):
        import engine
        events=[]
        assistant=engine.Assistant()
        assistant.voice='off'
        with patch.object(engine,'direct',side_effect=[{'ref':'one','name':'FreeMilk'},'Minimized.','Yes.']) as call, \
             patch.object(engine,'emit',side_effect=lambda **event:events.append(event)),patch.object(engine,'ask') as chat:
            for text in ('Is Free Milk running?', 'Minimize it.', 'Check if Text Edit is installed.'):
                await assistant.start(text)
                await assistant.current
            self.assertEqual([e['answer'] for e in events if e.get('answer')],['Yes.','Minimized.','Yes.'])
            self.assertEqual([c.args[0] for c in call.await_args_list],[
                {'name':'Free Milk','verb':'running'}, {'ref':'one','verb':'minimize'},
                {'name':'Text Edit','verb':'installed'}])
            chat.assert_not_called()

    async def test_lookup_does_not_treat_other_questions_as_app_names(self):
        from window_commands import app_question
        for phrase in ('What apps are open','What PDF is open','What windows do I have open',
                       'Is it open','Is this open','Is that open','Minimize the app that is open'):
            self.assertIsNone(app_question(phrase),phrase)
