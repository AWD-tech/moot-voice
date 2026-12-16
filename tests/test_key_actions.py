import unittest
from unittest.mock import patch,AsyncMock
import AppKit
import key_actions as keys
import engine


class FieldKeys(unittest.IsolatedAsyncioTestCase):
    def test_no_partial_unicode_or_arbitrary_shortcuts(self):
        value=AppKit.NSString.stringWithString_('A🌎B')
        self.assertEqual(keys.destination(value,(1,0),'shift right'),(1,2))
        self.assertEqual(keys.destination(value,(3,0),'shift left'),(1,2))
        self.assertEqual(keys.destination(value,(3,0),'command shift left'),(0,3))
        self.assertEqual(keys.destination(value,(3,0),'command a'),(0,4))
        self.assertIsNone(keys.destination(value,(1,2),'shift right'))
        for text in ('press Return','hit Command Q','press shift + Enter'):
            self.assertEqual(keys.parse(text),'')
        self.assertIsNone(keys.parse('type press return'))

    async def test_old_button_cannot_authorize_new_review(self):
        with patch.object(engine,'emit'),patch.object(engine,'direct',new_callable=AsyncMock) as driver:
            a=engine.Assistant()
            a.voice='off'
            a.publish_review('click first','First')
            old=a.review_id
            a.publish_review('click second','Second')
            await a.handle(dict(op='approve',reviewID=old))
            for phrase,token in [('confirm',None),('Confirm action!',old),('Run action',old)]:
                await a.handle(dict(op='send',text=phrase,reviewID=token))
                self.assertIsNone(a.current)
            driver.assert_not_awaited()
            self.assertEqual(a.pending[0],'click second')
            await a.handle(dict(op='approve',reviewID=a.review_id))
            await a.current
            self.assertEqual(driver.await_count,1)
            self.assertEqual(driver.await_args.args[0],'click second')
