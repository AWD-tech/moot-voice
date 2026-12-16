"""No real network, shell commands or installed user skills in these tests."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx
import skill_catalog as catalog


class CatalogTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.home/'skills'
        self.enterContext(patch.object(catalog, '_LOCAL', (self.root,)))
        self.enterContext(patch.object(catalog, '_CACHE', self.home/'cache/index.json'))
        self.routes = {}
        self.calls = []

        def request(req):
            url = str(req.url)
            self.calls.append(url)
            return self.routes.get(url, httpx.Response(404))
        original = httpx.AsyncClient
        self.enterContext(patch.object(catalog.httpx, 'AsyncClient', side_effect=lambda **kw:
            original(transport=httpx.MockTransport(request), **kw)))

    async def test_local_only_and_no_escape(self):
        manual = self.root/'make-pdf/SKILL.md'
        manual.parent.mkdir(parents=True)
        body = '---\ndescription: Make documents\n---\n# Workflow'
        manual.write_text(body)
        secret = self.home/'SKILL.md'
        secret.write_text('secret')
        other = self.root/'escape/SKILL.md'
        other.parent.mkdir()
        other.symlink_to(secret)
        result = await catalog.search('make pdf','local')
        self.assertEqual(len(result), 1)
        self.assertEqual(await catalog.load(result[0]), body)
        self.assertFalse(await catalog.search('escape','local'))
        with self.assertRaises(ValueError):
            await catalog.load(catalog.Skill('escape','local','local',str(other)))
        self.assertFalse(self.calls)

    async def test_skillboy_cache_and_untrusted_shard(self):
        index = catalog._BOY+'/skills.json'
        shard = catalog._BOY+'/d/12.json'
        self.routes[index] = httpx.Response(200,json=[
            dict(id='a', name='format-pdf', repo='org/doc',sh=12,description='Format documents')])
        self.routes[shard] = httpx.Response(200,json={'a':
            dict(repo='org/doc',raw_url='https://example.com/SKILL.md')})
        self.assertFalse(await catalog.search('format pdf','skillboy'))
        raw = catalog._RAW+'org/doc/main/.agents/skills/format-pdf/SKILL.md'
        self.routes[shard] = httpx.Response(200,json={'a':dict(repo='org/doc',raw_url=raw)})
        self.routes[raw] = httpx.Response(200,text='Manual text')
        result = await catalog.search('format pdf','skillboy')
        self.assertEqual(await catalog.load(result[0]),'Manual text')
        self.assertEqual(self.calls,[index,shard,shard,raw])

    async def test_nested_skills_sh(self):
        self.routes['https://skills.sh/api/search?q=pdf&limit=4'] = httpx.Response(200,json={
            'skills':[{'source':'../bad','skillId':'oops'},{'source':'org/doc','skillId':'pdf'}]})
        tree = 'https://api.github.com/repos/org/doc/git/trees/HEAD?recursive=1'
        self.routes[tree] = httpx.Response(200,json={'tree':[
            dict(type='blob',mode='100644',path='folder/pdf/SKILL.md')]})
        raw = catalog._RAW+'org/doc/HEAD/folder/pdf/SKILL.md'
        self.routes[raw] = httpx.Response(200,text='Instructions')
        result = await catalog.search('pdf','skills.sh')
        self.assertEqual(len(result),1)
        self.assertEqual(await catalog.load(result[0]),'Instructions')

    async def test_untrusted_paths_and_queries(self):
        for path in ('../other','a/../b','a/%2E%2E/b','x?','x#','a\\b',''):
            with self.assertRaises(ValueError):
                await catalog.load(catalog.Skill('pdf','skills.sh','org/doc',
                    catalog._RAW+'org/doc/'+path+'/SKILL.md'))
        for query in ('', 'x'*81,'email@example.org','https://example.com','../secret'):
            self.assertEqual(await catalog.search(query),[])
        self.assertFalse(self.calls)

    async def test_reject_redirect_and_oversize(self):
        raw = catalog._RAW+'org/doc/main/SKILL.md'
        skill = catalog.Skill('pdf','skillboy','org/doc',raw)
        for response in (httpx.Response(302,headers={'Location':'https://example.com'}),
                         httpx.Response(200,content=b'x'*(catalog._BODY_SIZE+1)),
                         httpx.Response(200,text='<html>Oops')):
            self.routes[raw] = response
            with self.assertRaises(ValueError):
                await catalog.load(skill)
        self.assertEqual(self.calls,[raw]*3)
