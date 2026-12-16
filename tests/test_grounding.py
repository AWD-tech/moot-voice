"""Direct chat, authorization and interruption tests with no network or real input."""
import asyncio
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch, AsyncMock, Mock

import engine
import quick


class Chat(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.agent=engine.Assistant()
        self.agent.name='Codex'
        self.agent.voice='off'
        self.events=[]
        self.enterContext(patch.object(engine,'emit',side_effect=lambda **e:self.events.append(e)))
        self.provider=self.enterContext(patch.object(engine,'ask',new_callable=AsyncMock))
        self.driver=self.enterContext(patch.object(engine,'direct',new_callable=AsyncMock))
        self.capture=self.enterContext(patch.object(self.agent.screen,'request',new_callable=AsyncMock))

    async def say(self,text):
        self.events.clear()
        await self.agent.handle(dict(op='send',text=text,reviewID=self.agent.review_id))
        if self.agent.current:await self.agent.current
        return next((e.get('answer') for e in reversed(self.events) if e.get('answer')),'')

    async def test_capability_then_fresh_focus_then_followup(self):
        for line in ('What can you do?', 'Can you identify apps and read screen text?',
                     'Why did you say you cannot see my screen or verify results?',
                     'Can you actually see my current screen?', 'Can you verify results?'):
            self.driver.return_value='Local Mac status'
            self.assertEqual(await self.say(line),'Local Mac status',line)
            self.assertEqual(self.driver.await_args.args[2],'local/capabilities')
        for i,line in enumerate(('Identify the focused app.', 'Which application has focus?',
                                'Tell me which app is currently in focus.', 'What is focused?',
                                'What about now?', 'And now?', 'Name the active app on my Mac.')):
            self.driver.return_value={'name':'App '+str(i),'ref':None}
            self.assertEqual(await self.say(line),'App '+str(i),line)
            self.assertEqual(self.driver.await_args.args[2],'identify')
        self.assertIn('couldn’t verify a window',await self.say('Minimize it'))
        self.capture.assert_not_awaited()
        self.provider.assert_not_awaited()

    async def test_explicit_read_is_local_and_does_not_seed_chat(self):
        self.capture.return_value={'answer':'Local-only text.'}
        self.assertEqual(await self.say('Read the text on my screen'),'Local-only text.')
        self.capture.assert_awaited_once_with('read')
        self.assertEqual(await self.say('Can you read the text on my screen?'),'Local-only text.')
        self.assertEqual(await self.say('Could you read the PDF open on my screen?'),'Local-only text.')
        self.assertEqual(self.capture.await_args.args,('pdf_read',))
        self.provider.assert_not_awaited()
        self.provider.return_value=('Hello','')
        self.assertEqual(await self.say('Tell me a joke'),'Hello')
        self.assertNotIn('Local-only',repr(self.provider.await_args))


    async def test_repeat_observes_a_changed_screen_not_previous_text(self):
        for request,op in [('Describe my screen','summary'),('Read the text on my screen','read'),
                           ('Which PDF is open?', 'pdf_title')]:
            with self.subTest(request=request):
                self.capture.reset_mock()
                self.capture.side_effect=[{'answer':'Copper Comet'}, {'answer':'Plum Rainbow'},
                                          {'answer':'Third label'}]
                self.assertEqual(await self.say(request),'Copper Comet')
                self.assertEqual(await self.say('What about now?'),'Plum Rainbow')
                self.assertEqual(await self.say('And now?'),'Third label')
                self.assertEqual([item.args for item in self.capture.await_args_list],[(op,)]*3)
        self.provider.assert_not_awaited()
        self.assertFalse(self.agent.hist['Codex'])

    async def test_observation_intent_expires_and_clears(self):
        for change in ('stop','new topic','change provider','timeout'):
            with self.subTest(change=change):
                self.capture.reset_mock()
                self.capture.return_value={'answer':'Copper Comet'}
                self.provider.return_value=('Conversation','')
                with patch.object(engine,'time',monotonic=Mock(return_value=20)) as clock:
                    await self.say('Describe my screen')
                    if change=='timeout':clock.monotonic.return_value+=121
                    elif change=='change provider':
                        await self.agent.handle({'op':'options','provider':'Grok','voice':'off'})
                    else:await self.say(change)
                    self.assertEqual(await self.say('What about now?'),'Conversation')
                    self.capture.assert_awaited_once()

    async def test_result_rechecks_window_never_accepts_model_claim(self):
        self.driver.side_effect=[{'name':'Notes','ref':'N'},'Minimized.','It’s in front.']
        self.assertEqual(await self.say('Minimize Notes'),'Minimized.')
        self.assertEqual(await self.say('Did that work?'),'It’s in front.')
        self.assertEqual(self.driver.await_args.args[0],{'verb':'state','ref':'N'})
        await self.say('Stop')
        self.assertIn('No recent action',await self.say('Did it work?'))
        self.provider.assert_not_awaited()

    async def test_model_cannot_attest_access_or_supply_a_sensitive_command(self):
        self.driver.return_value='Local grant check.'
        for reply in ('I can’t see your screen.', 'I verified your window.', 'The active app is Mail.'):
            self.provider.return_value=(reply,'')
            self.assertEqual(await self.say('Tell me a joke'),'Local grant check.')
            self.assertEqual(self.driver.await_args.args[2],'local/capabilities')
        self.driver.reset_mock()
        for action in ('Click Send','Type sensitive text','Click Delete'):
            self.provider.return_value=('',action)
            await self.say('Help me get organized.')
            self.assertIsNone(self.agent.pending)
        self.driver.assert_not_awaited()

    async def test_explicit_consequence_requires_review_bound_to_one_request(self):
        self.driver.side_effect=[{'app':'Mail'},'The reviewed target changed or expired. Ask again.']
        self.assertEqual(await self.say('Click Send'),'Click Send in Mail. Check the destination and contents before confirming.')
        self.assertEqual(self.driver.await_args.args[2],'remember')
        self.assertIn('changed',await self.say('Confirm'))
        self.assertEqual(self.driver.await_args.args[2],'reviewed')
        self.assertIn('couldn’t verify',await self.say('Did that work?'))
        await self.say('Confirm')
        self.assertEqual(self.driver.await_count,2)

    async def test_barge_in_stops_control_and_drops_late_success(self):
        started=asyncio.Event()
        async def acting(action,stop,check):
            started.set()
            await stop.wait()
            return 'Scroll verified.'
        self.driver.side_effect=acting
        await self.agent.start('Scroll down')
        await asyncio.wait_for(started.wait(),1)
        self.agent.interrupt()
        await asyncio.wait_for(self.agent.current,1)
        self.assertTrue(self.agent.stop.is_set())
        self.assertNotIn('Scroll verified.',str(self.events))
        self.assertIsNone(self.agent.receipt)

    async def test_cancelled_pipe_cannot_return_an_old_response(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            (folder/'quick.py').write_text("""
import sys,json,time
if '--signal-ready' in sys.argv:print('ready',flush=True)
for line in sys.stdin:
    command=json.loads(line)['action']
    if command=='first':
        print(json.dumps({'progress':'starting'}),flush=True)
        time.sleep(.1)
    print(json.dumps(command),flush=True)
""")
            # The driver was mocked for other tests in this class.
            with patch.object(engine,'V',folder),patch.object(engine,'driver',None):
                try:
                    task=asyncio.create_task(real_direct('first',asyncio.Event(),False))
                    async with asyncio.timeout(2):
                        while not self.events:await asyncio.sleep(.01)
                    task.cancel()
                    with self.assertRaises(asyncio.CancelledError):await task
                    self.assertIsNone(engine.driver)
                    self.assertEqual(await real_direct('second',asyncio.Event(),False),'second')
                finally:
                    if engine.driver:await engine.retire(engine.driver)


real_direct=engine.direct


class MacGuard(unittest.TestCase):
    def test_name_survives_missing_accessible_window(self):
        owner=Mock()
        owner.localizedName.return_value='Notes'
        owner.bundleIdentifier.return_value='example.notes'
        with patch.object(quick,'front',return_value=87381),patch.object(quick,'ready',return_value=True), \
             patch.object(quick,'kit') as kit,patch.object(quick,'ax'),patch.object(quick,'attr',return_value=None):
            kit.NSRunningApplication.runningApplicationWithProcessIdentifier_.return_value=owner
            self.assertEqual(quick.WindowReference().identify(),{'name':'Notes','ref':None})

    def test_failed_review_seals_zero_steps_before_dispatch(self):
        messages=[]
        with patch.object(quick,'perform',return_value='Window changed.'),patch('steps.execute') as runner:
            result=quick.execute_steps(['click Cobalt','click Jade'],threading.Event(),messages.append)
            self.assertEqual(result,'Window changed.')
            self.assertEqual(messages,[{'checkpoint':'sealed','count':0}])
            runner.assert_not_called()

    def test_stable_review_rejects_different_window_control_or_document(self):
        for change in ('pid','window','document','element','label','field','time','action','allow'):
            with self.subTest(change=change),patch.object(quick,'front',return_value=88232) as front, \
                patch.object(quick,'kit') as kit,patch.object(quick,'ready',return_value=True), \
                patch.object(quick,'ax') as ax,patch.object(quick,'input_stamp',return_value=(1,)), \
                patch.object(quick,'find',return_value=[('button',(10,10))]) as find, \
                patch.object(quick,'window_rect',return_value=(0,0,500,500)),patch.object(quick,'point',return_value=(10,10)), \
                patch.object(quick,'hit',return_value=True),patch.object(quick,'on_display',return_value=True):
                kit.NSRunningApplication.runningApplicationWithProcessIdentifier_.return_value.localizedName.return_value='Mail'
                ax.AXUIElementCreateApplication.return_value='app'
                props={'FocusedWindow':'window','FocusedUIElement':'button','Children':[],'Window':'window','Role':'AXButton','Title':'Send','Enabled':True,'Minimized':False}
                clock=Mock(return_value=10)
                with patch.object(quick,'attr',side_effect=lambda o,k:props.get(k)), \
                     patch.object(quick,'time',monotonic=clock):
                    stop=threading.Event()
                    self.assertEqual(quick.perform('Click Send',stop,'remember'),{'app':'Mail'})
                    if change=='pid':front.return_value+=1
                    if change=='window':props['FocusedWindow']='other'
                    if change=='document':props['Document']='other'
                    if change=='element':find.return_value=[('different',(10,10))]
                    if change=='label':props['Help']='Send to someone else'
                    if change=='field':props['FocusedUIElement']='another field'
                    if change=='time':clock.return_value+=50
                    if change=='allow':
                        def pressed(o,action):
                            props['Title']='Sent'
                            return 0
                        ax.AXUIElementPerformAction.side_effect=pressed
                    request='Click Buy' if change=='action' else 'Click Send'
                    answer=quick.perform(request,stop,'reviewed')
                    quick.perform(request,stop,'reviewed')
                    if change=='allow':
                        self.assertEqual(answer,'Control change verified.')
                        ax.AXUIElementPerformAction.assert_called_once()
                    else:ax.AXUIElementPerformAction.assert_not_called()

    def test_unexpected_sensitive_identifier_stops_before_click(self):
        props={'Window':'win','Title':'Go','Enabled':True,'Role':'AXButton','Identifier':'sendMessage'}
        with patch.object(quick,'find',return_value=[('button',(10,10))]), \
             patch.object(quick,'attr',side_effect=lambda o,k:props.get(k)):
            error=quick.click_target('click Go','win',threading.Event())
            self.assertIn('sensitive',error)

    def test_hide_return_code_alone_is_not_proof(self):
        owner=Mock()
        owner.processIdentifier.return_value=77009
        owner.isHidden.return_value=False
        owner.isTerminated.return_value=False
        owner.hide.return_value=True
        ref=quick.WindowReference()
        ref.saved=('id',quick.time.monotonic(),owner,'win')
        ref.origin=(b'doc',)
        ref.implicit=False
        with patch.object(quick,'ready',return_value=True),patch.object(quick,'ax'), \
                patch.object(quick,'context',return_value=(None,b'doc')),patch.object(quick,'time',monotonic=quick.time.monotonic), \
                patch.object(quick,'attr',return_value=['win']):
            result=ref.act({'ref':'id','verb':'hide'},threading.Event())
        self.assertIn('couldn’t verify',result)
        owner.hide.assert_called_once()

    def test_input_change_stops_in_flight_action(self):
        with patch.object(quick,'input_stamp',side_effect=[(1,),(1,),(2,)]):
            guard=quick.InputGuard(threading.Event())
            self.assertFalse(guard.is_set())
            self.assertTrue(guard.is_set())

    def test_mouse_up_even_on_interruption_or_failed_post(self):
        for cause in ('error','interrupt'):
            with self.subTest(cause=cause),patch.object(quick,'q') as q:
                q.CGEventSourceButtonState.return_value=False
                q.CGEventCreateMouseEvent.side_effect=lambda src,kind,pt,button:kind
                posted=[]
                def post(_,event):
                    posted.append(event)
                    if cause=='error' and len(posted)==1:raise RuntimeError()
                q.CGEventPost.side_effect=post
                guard=lambda:not posted
                if cause=='error':
                    with self.assertRaises(RuntimeError):quick.gesture((1,1),(2,2),guard)
                else:self.assertEqual(quick.gesture((1,1),(2,2),guard),'Stopped.')
                self.assertEqual(posted,[q.kCGEventLeftMouseDown,q.kCGEventLeftMouseUp])
                self.assertTrue(all(event.args[0]==q.kCGSessionEventTap for event in q.CGEventPost.call_args_list))
