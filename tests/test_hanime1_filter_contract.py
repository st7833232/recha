"""Offline regression tests for the catalog filter contract."""
import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[1] / 'py' / 'hanime1_v3.py'
spec = importlib.util.spec_from_file_location('catalog_filter_adapter', path)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class FilterContract(unittest.TestCase):
    def test_fallback_metadata(self):
        s = m.Spider()
        s._get = lambda *args: m.DOM('<html></html>').root
        try:
            data = s.homeContent(True)
            self.assertGreater(len(data['class']), 1)
            groups = data['filters']['all']
            for key in ('sort', 'tag_1'):
                self.assertTrue(any(g['key']==key and len(g['value'])>1 for g in groups))
        finally:
            s.destroy()

    def test_false_filter_flag(self):
        s = m.Spider()
        calls = []
        s._list = lambda *args, **kw: calls.append(kw) or {'list': []}
        try:
            extend = {'tag_1':'A','tag_2':'B','sort':'Newest'}
            s.categoryContent('Example','1',False,extend)
            self.assertEqual(calls[0]['extend'],extend)
            self.assertEqual(calls[0]['genre'],'Example')
        finally:
            s.destroy()

    def test_custom_controls(self):
        root = m.DOM("""<button data-name="genre" data-value="Example">Example</button>
          <a href="/search?tags%5B%5D=A">A</a>
          <a class="page-link" href="/search?page=2&tags%5B%5D=B">2</a>
          <label for="c">C</label><input type="checkbox" name="tags[]" id="c" value="C">
          <select name="sort"><option value="Newest">Newest</option></select>""").root
        self.assertEqual(m.options(root,'genre'),{'Example':'Example'})
        self.assertEqual(m.options(root,'tags[]'),{'A':'A','C':'C'})
        self.assertEqual(m.options(root,'sort'),{'Newest':'Newest'})

    def test_and_and_sort(self):
        s = m.Spider()
        s.tags = {'A':'Alpha','B':'Beta'}
        calls = []
        html = '<div class="content-padding-new">' + ''.join(
            '<div class="horizontal-card"><a href="/watch?v='+str(i)+'"><img src="https://example.invalid/a.jpg"><div class="title">Item</div></a></div>' for i in range(1,4))+'</div>'
        s._get = lambda path, params: calls.append(params) or m.DOM(html).root
        s._detail = lambda vid: ({'1':{'Alpha','Beta'},'2':{'Alpha'},'3':{'Beta'}}[vid],{})
        try:
            data=s.categoryContent('all','1',False,{'tag_1':'A','tag_2':'B','tag_3':'A','sort':'Newest'})
            self.assertEqual([x['vod_id'] for x in data['list']],['1'])
            self.assertEqual([v for k,v in calls[0] if k=='tags[]'],['A','B'])
            self.assertIn(('sort','Newest'),calls[0])
            self.assertNotIn('broad',dict(calls[0]))
        finally:
            s._session.close()

    def test_missing_metadata_is_not_a_negative_match(self):
        s = m.Spider()
        s.tags = {'A':'Alpha'}
        html = '<div class="content-padding-new"><div class="horizontal-card"><a href="/watch?v=1"><img src="https://example.invalid/a.jpg"><div class="title">Item</div></a></div></div>'
        s._get = lambda *args: m.DOM(html).root
        s._detail = lambda vid: (set(), {})
        try:
            with self.assertRaisesRegex(m.FilterVerificationError, r'unverified=1'):
                s.categoryContent('all','1',False,{'tag_1':'A'})
            s._detail = lambda vid: ({'Beta'}, {})
            self.assertEqual(s.categoryContent('all','1',False,{'tag_1':'A'})['list'], [])
        finally:
            s._session.close()

    def test_detail_request_error_is_explicit(self):
        s = m.Spider()
        html = '<div class="content-padding-new"><div class="horizontal-card"><a href="/watch?v=1"><img src="https://example.invalid/a.jpg"><div class="title">Item</div></a></div></div>'
        s._get = lambda *args: m.DOM(html).root
        def unavailable(vid):
            raise m.requests.Timeout()
        s._detail = unavailable
        try:
            with self.assertRaisesRegex(m.FilterVerificationError, r'candidates=1; unverified=1'):
                s.categoryContent('all','1',False,{'tag_1':'A'})
        finally:
            s._session.close()

if __name__ == '__main__':
    unittest.main()
