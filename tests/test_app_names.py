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

    def test_named_window_requests_keep_browser_identity(self):
        for phrase,command in [
            ('show Google Chrome on my Mac', ('show','Google Chrome')),
            ('show Google Chrome to me', ('show','Google Chrome')),
            ('bring the Chrome browser to the front', ('show','Chrome browser')),
            ('pull up Google Chrome', ('show','Google Chrome')),
            ('open up Google Chrome', ('open','Google Chrome')),
            ('minimize the Chrome browser window that I have open on my Mac', ('minimize','Chrome browser')),
        ]:
            self.assertEqual(window_command(phrase),command,phrase)
        for phrase in ('bring the Pay button to the front','pull up Safari then click Send',
                       'open up the link','bring Chrome to the front and submit'):
            self.assertIsNone(window_command(phrase),phrase)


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


class ShowMinimizedTests(unittest.TestCase):
    def setUp(self):
        self.ref=quick.WindowReference()
        self.owner=Mock()
        self.owner.localizedName.return_value='Google Chrome'
        self.owner.processIdentifier.return_value=123
        self.owner.isTerminated.return_value=False
        self.owner.isHidden.return_value=False
        self.owner.bundleURL.return_value.isFileURL.return_value=True
        self.stop=Mock()
        self.stop.is_set.return_value=False
        self.windows=['first','second']
        self.values={('app','Windows'):self.windows,('app','FocusedWindow'):None}
        for w in self.windows:
            self.values[w,'Subrole']='AXStandardWindow'
            self.values[w,'Minimized']=True
        self.enterContext(patch.object(quick,'attr',side_effect=lambda o,k:self.values.get((o,k))))
        self.enterContext(patch.object(quick,'front',return_value=123))
        self.enterContext(patch.object(quick.time,'sleep'))
        self.workspace=self.enterContext(patch.object(quick.kit,'NSWorkspace')).sharedWorkspace.return_value
        self.restore=self.enterContext(patch.object(self.ref,'act',return_value='Restored.'))

    def show(self):
        return self.ref.show_minimized_app(self.owner,'app',self.windows,self.stop)

    def test_last_verified_minimize_wins_without_reopening(self):
        self.ref.saved=('token',quick.time.monotonic(),self.owner,'second')
        self.ref.minimized_token='token'
        self.assertEqual(self.show(),'Focused Google Chrome.')
        self.restore.assert_called_once_with({'ref':'token','verb':'restore'},self.stop)
        self.workspace.openURL_.assert_not_called()
        self.restore.return_value='The window or document changed.'
        self.assertIn('changed',self.show())
        self.workspace.openURL_.assert_not_called()

    def test_let_app_select_then_require_visible_window(self):
        def reveal(url):
            self.values['app','FocusedWindow']='second'
            self.values['second','Minimized']=False
            return True
        self.workspace.openURL_.side_effect=reveal
        self.assertEqual(self.show(),'Focused Google Chrome.')
        self.workspace.openURL_.assert_called_once_with(self.owner.bundleURL())
        self.restore.assert_not_called()

    def test_no_false_success_or_dispatch_after_stop(self):
        self.workspace.openURL_.return_value=True
        self.assertIn('verify',self.show())
        self.stop.is_set.return_value=True
        self.assertEqual(self.show(),'Stopped.')
        self.workspace.openURL_.assert_called_once()


class AppFocusTests(unittest.TestCase):
    """Run the named command paths without touching the desktop."""
    def setUp(self):
        self.path=Path('/Applications/SampleWriter.app')
        self.owner=Mock()
        self.owner.localizedName.return_value='SampleWriter'
        self.owner.processIdentifier.return_value=123
        self.owner.isTerminated.return_value=False
        self.owner.isHidden.return_value=False
        self.url=self.owner.bundleURL.return_value
        self.url.isFileURL.return_value=True
        self.url.path.return_value=str(self.path)
        self.stop=Mock()
        self.stop.is_set.return_value=False
        self.values={('app','Windows'):['win'],('app','FocusedWindow'):'win',
                     ('win','Subrole'):'AXStandardWindow',('win','Minimized'):False}
        self.ref=quick.WindowReference()
        self.enterContext(patch.object(quick,'window_reference',self.ref))
        self.enterContext(patch.object(quick,'input_stamp',return_value=(0,)))
        self.enterContext(patch.object(quick,'ready',return_value=True))
        self.enterContext(patch.object(quick.time,'sleep'))
        self.enterContext(patch.object(quick,'context',return_value=(None,'doc')))
        self.front=self.enterContext(patch.object(quick,'front',return_value=123))
        self.attr=self.enterContext(patch.object(quick,'attr',side_effect=self.read))
        self.running=self.enterContext(patch.object(quick,'running_apps',return_value=[self.owner]))
        self.paths=self.enterContext(patch.object(app_names,'installed',return_value=[self.path]))
        self.ax=self.enterContext(patch.object(quick,'ax'))
        self.ax.AXUIElementCreateApplication.return_value='app'
        self.kit=self.enterContext(patch.object(quick,'kit'))
        self.kit.NSRunningApplication.runningApplicationWithProcessIdentifier_.return_value=self.owner
        self.workspace=self.kit.NSWorkspace.sharedWorkspace.return_value

    def read(self,element,key):
        return self.values.get((element,key))

    def show(self,verb='show'):
        return quick.perform(verb+' Sample Writer',self.stop)

    def remember(self):
        self.ref.saved=('token',quick.time.monotonic(),self.owner,'win')
        self.ref.minimized_token='token'
        self.ref.origin=('doc',)
        self.ref.implicit=False

    def restore(self,window,key,value):
        self.values[window,'Minimized']=value
        return 0

    def test_running_requires_fresh_visible_focus(self):
        self.assertEqual(self.show('switch to'),'Focused SampleWriter.')
        self.workspace.openURL_.assert_not_called()
        for key,value in [(('app','Windows'),[]),(('app','Windows'),None),
                          (('app','FocusedWindow'),None),(('win','Subrole'),'AXDialog')]:
            with self.subTest(key=key,value=value),patch.dict(self.values,{key:value}):
                self.assertIn('verify',self.show())

    def test_show_multiple_documents_uses_app_focus_without_choosing_a_document(self):
        self.values.update({('app','Windows'):['win','second'], ('app','FocusedWindow'):None,
                            ('second','Subrole'):'AXStandardWindow',('second','Minimized'):False})
        def activate(options):
            self.values['app','FocusedWindow']='second'
            return True
        self.owner.activateWithOptions_.side_effect=activate
        self.assertEqual(self.show(),'Focused SampleWriter.')
        self.workspace.openURL_.assert_not_called()
        self.ax.AXUIElementSetAttributeValue.assert_not_called()
        self.ax.AXUIElementPerformAction.assert_not_called()

    def test_minimize_can_use_visible_main_but_never_an_arbitrary_window(self):
        self.values.update({('app','Windows'):['win','a','b'], ('win','Minimized'):True,
                            ('a','Subrole'):'AXStandardWindow',('a','Minimized'):False,
                            ('b','Subrole'):'AXStandardWindow',('b','Minimized'):False})
        self.assertIsNone(quick.choose_window('app','minimize'))
        self.values['app','MainWindow']='b'
        self.assertEqual(quick.choose_window('app','minimize'),'b')
        self.values['app','FocusedWindow']='sheet'
        self.assertIsNone(quick.choose_window('app','minimize'))

    def test_show_followup_cannot_capture_a_background_or_replaced_window(self):
        request={'name':'SampleWriter','verb':'focus'}
        self.front.return_value=456
        self.assertFalse(self.ref.identify(request).get('ref'))
        self.front.return_value=123
        target=self.ref.identify(request)
        self.assertTrue(target.get('ref'))
        self.values['app','FocusedWindow']='another'
        result=self.ref.act({'ref':target['ref'],'verb':'minimize'},self.stop)
        self.assertIn('changed',result)
        self.ax.AXUIElementSetAttributeValue.assert_not_called()

    def test_focus_must_still_be_listed_after_activation(self):
        def activate(options):
            self.values['app','Windows']=[]
            return True
        self.owner.activateWithOptions_.side_effect=activate
        self.assertIn('verify',self.show('focus'))

    def test_no_windows_and_single_minimized_use_app_reopen(self):
        for windows in ([],['win']):
            with self.subTest(windows=windows):
                self.values['app','Windows']=windows
                self.values['app','FocusedWindow']=None
                self.values['win','Minimized']=True
                def reveal(url):
                    self.values['app','Windows']=['win']
                    self.values['app','FocusedWindow']='win'
                    self.values['win','Minimized']=False
                    return True
                self.workspace.openURL_.side_effect=reveal
                self.assertEqual(self.show('open'),'Focused SampleWriter.')
                self.workspace.openURL_.assert_called_once_with(self.url)
                self.workspace.openURL_.reset_mock()
        self.ax.AXUIElementSetAttributeValue.assert_not_called()
        self.owner.activateWithOptions_.assert_not_called()

    def test_cold_launch_requires_matching_bundle_pid_and_visible_focus(self):
        self.running.return_value=[]
        self.assertEqual(self.show('open'),'Opened SampleWriter.')
        self.kit.NSURL.fileURLWithPath_.assert_called_once_with(str(self.path))
        for method,bad in [(self.url.path,'/tmp/SampleWriter.app'),(self.url.isFileURL,False),
                           (self.owner.processIdentifier,456),(self.owner.isTerminated,True),
                           (self.owner.isHidden,True)]:
            original=method.return_value
            with self.subTest(method=method):
                method.return_value=bad
                self.assertIn('verify',self.show('open'))
            method.return_value=original
        for key,value in [(('app','Windows'),[]),(('app','FocusedWindow'),None),
                          (('win','Minimized'),True),(('win','Subrole'),'AXDialog')]:
            with self.subTest(key=key),patch.dict(self.values,{key:value}):
                self.assertIn('verify',self.show('open'))

    def test_ambiguity_never_dispatches(self):
        self.running.return_value=[self.owner,Mock()]
        self.assertIn('More than one',self.show())
        self.running.return_value=[]
        self.paths.return_value=[self.path,Path('/tmp/SampleWriter.app')]
        self.assertIn('More than one',self.show())
        self.owner.activateWithOptions_.assert_not_called()
        self.workspace.openURL_.assert_not_called()

    def test_focus_change_during_visibility_check_is_not_success(self):
        def read(element,key):
            if key=='Minimized' and self.owner.activateWithOptions_.called:
                self.front.return_value=456
            return self.read(element,key)
        self.attr.side_effect=read
        self.assertIn('verify',self.show())

    def test_late_stop_wins_during_visible_focus_check(self):
        for mode in ('running','cold','reopen'):
            with self.subTest(mode=mode):
                self.stop.is_set.return_value=False
                self.running.return_value=[] if mode=='cold' else [self.owner]
                self.values['win','Minimized']=mode=='reopen'
                self.workspace.openURL_.reset_mock()
                self.owner.activateWithOptions_.reset_mock()
                def read(element,key):
                    if self.workspace.openURL_.called or self.owner.activateWithOptions_.called:
                        self.values['win','Minimized']=False
                        if key=='Minimized':self.stop.is_set.return_value=True
                    return self.read(element,key)
                self.attr.side_effect=read
                self.assertEqual(self.show(),'Stopped.')

    def test_missing_remembered_window_does_not_reopen_another(self):
        self.remember()
        self.values.update({('app','Windows'):['two','three'],('app','FocusedWindow'):None})
        for window in ('two','three'):
            self.values[window,'Subrole']='AXStandardWindow'
            self.values[window,'Minimized']=True
        self.assertIn('changed',self.show())
        self.workspace.openURL_.assert_not_called()
        self.ax.AXUIElementSetAttributeValue.assert_not_called()

    def test_exact_restore_checks_own_focus_after_activation(self):
        self.remember()
        self.values['win','Minimized']=True
        self.ax.AXUIElementSetAttributeValue.side_effect=self.restore
        def activate(options):
            self.values['app','Windows']=[]
            return True
        self.owner.activateWithOptions_.side_effect=activate
        self.assertIn('verify',self.show())
        self.workspace.openURL_.assert_not_called()
        self.ax.AXUIElementSetAttributeValue.assert_called_once_with('win','AXMinimized',False)

    def test_exact_restore_rechecks_document_and_stop(self):
        for mode in ('same','replaced','stop'):
            with self.subTest(mode=mode):
                self.remember()
                self.stop.is_set.return_value=False
                self.values['win','Minimized']=True
                self.ax.AXUIElementSetAttributeValue.side_effect=self.restore
                def read(element,key):
                    if key=='FocusedWindow' and not self.values['win','Minimized'] and mode=='stop':
                        self.stop.is_set.return_value=True
                    return self.read(element,key)
                self.attr.side_effect=read
                def document(window):
                    changed=mode=='replaced' and not self.values['win','Minimized']
                    return None,'other' if changed else 'doc'
                with patch.object(quick,'context',side_effect=document):
                    result=self.show()
                if mode=='same':self.assertEqual(result,'Focused SampleWriter.')
                elif mode=='stop':self.assertEqual(result,'Stopped.')
                else:self.assertIn('changed',result)
                self.workspace.openURL_.assert_not_called()

    def test_stop_during_unhide_blocks_activation(self):
        self.remember()
        self.values['win','Minimized']=True
        self.ax.AXUIElementSetAttributeValue.side_effect=self.restore
        def hidden():
            if self.owner.unhide.called:
                self.stop.is_set.return_value=True
                return False
            return True
        self.owner.isHidden.side_effect=hidden
        self.assertEqual(self.show(),'Stopped.')
        self.owner.activateWithOptions_.assert_not_called()

    def test_named_launch_needs_only_the_new_foreground(self):
        self.running.return_value=[]
        self.front.side_effect=lambda:123 if self.workspace.openURL_.called else -1
        self.assertIn('Focus the target',quick.perform('show this window',self.stop))
        self.workspace.openURL_.assert_not_called()
        self.assertEqual(self.show('open'),'Opened SampleWriter.')
        self.ax.AXUIElementCreateApplication.assert_called_once_with(123)
