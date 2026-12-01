import sys
import unittest
from pathlib import Path
import random
import tempfile
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from document_reader import prepare_pages, read_document, Chunk
from generator import validate, generate, GenerationError, DEFAULT_MODEL, ask
import storage

TEXT='Токенізатор перетворює текст на числові ідентифікатори. Трансформер використовує механізм уваги для обробки послідовностей.'

class CoreTests(unittest.TestCase):
    def test_txt(self):
        chunks, info=read_document('lecture.txt',TEXT.encode())
        self.assertEqual(chunks[0].text,TEXT)
        self.assertIsNone(chunks[0].page)
    def test_pdf(self):
        import fitz
        with fitz.open() as doc:
            page=doc.new_page()
            page.insert_text((50,50),'A transformer uses attention. Tokenization converts text into token identifiers. This is a sample lecture.')
            data=doc.tobytes()
        chunks,_=read_document('test.pdf',data)
        self.assertEqual(chunks[0].page,1)
    def test_scan(self):
        with self.assertRaises(ValueError): prepare_pages([(1,'')])
    def test_split(self):
        chunks,_=prepare_pages([(1,TEXT*100)])
        self.assertGreater(len(chunks),1)
        self.assertTrue(all(len(c.text)<=2600 for c in chunks))
    def test_validate_quiz(self):
        chunk=Chunk(2,TEXT,'chunk-1')
        item={'question':'Що робить токенізатор?','answer':'Створює ID','quote':TEXT.split('.')[0]+'.','distractors':['Навчає ваги','Обчислює loss','Зберігає модель']}
        seen=set()
        card=validate(item,'quiz',chunk,seen,random.Random(42))
        self.assertEqual(card['options'][card['correct_index']],card['answer'])
        self.assertEqual(card['source_page'],2)
        with self.assertRaises(ValueError): validate(item,'quiz',chunk,seen,random.Random(42))
        item['quote']='Це вигадана цитата.'
        with self.assertRaises(ValueError): validate(item,'quiz',chunk,set(),random.Random(42))
    def test_duplicate_options(self):
        item={'question':'Що робить токенізатор?','answer':'ID','quote':TEXT,'distractors':['ID','Інше','Щось']}
        with self.assertRaises(ValueError): validate(item,'quiz',Chunk(1,TEXT,'x'),set(),random.Random(42))
    def test_generation_mixed(self):
        calls=[]
        def fake(model,chunk,kind,n,difficulty,language,old):
            result=[]
            for i in range(n):
                calls.append(1)
                result.append({'question':f'Тестове питання номер {len(calls)}?', 'answer':'Правильна відповідь','quote':TEXT,'distractors':['Один','Два','Три']})
            return result,{'prompt_eval_count':50,'eval_count':20}
        cards,stats=generate([Chunk(1,TEXT,'x')],DEFAULT_MODEL,5,'mixed','easy','Ukrainian',request=fake)
        self.assertEqual(len(cards),5)
        self.assertEqual(sum(c['type']=='quiz' for c in cards),3)
        self.assertTrue(stats['complete'])
    def test_generation_partial(self):
        def fake(*args): raise GenerationError('Offline test')
        cards,stats=generate([Chunk(1,TEXT,'x')],DEFAULT_MODEL,5,'quiz','easy','Ukrainian',request=fake)
        self.assertEqual(cards,[])
        self.assertFalse(stats['complete'])
        self.assertEqual(stats['requests'],1)
    def test_api_payload(self):
        from unittest.mock import Mock
        response=Mock()
        response.json.return_value={'message':{'content':'{"items":[]}'},'eval_count':3}
        with patch('generator.requests.post',return_value=response) as post:
            items,usage=ask(DEFAULT_MODEL,Chunk(1,TEXT,'x'),'quiz',2,'easy','Ukrainian',[])
            payload=post.call_args.kwargs['json']
            self.assertEqual(payload['think'],False)
            self.assertEqual(payload['format']['type'],'object')
            self.assertEqual(usage['eval_count'],3)
    def test_comparison_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            with patch.object(storage,'DATA',p/'local'),patch.object(storage,'EVIDENCE',p/'evidence'),patch.object(storage,'ROOT',p):
                r=storage.new_run('Test',DEFAULT_MODEL,{}, {}, [], {'complete':True,'requested':5,'seconds':20}, {'count':5,'seconds':100,'correct':4},'hash')
                r['review']={'seconds':10,'approved_indices':[0,1,2,3,4]}
                storage.save(r)
                self.assertEqual(storage.history()[0]['id'],r['id'])
                self.assertEqual(storage.compare(r)['saving_pct'],70)
                storage.export_run(r)
                (p/'report.md').write_text('Hello\n<!-- METRICS_START -->\nold\n<!-- METRICS_END -->\nBye',encoding='utf-8')
                storage.update_report()
                text=(p/'report.md').read_text(encoding='utf-8')
                self.assertIn('70.0%',text)
                self.assertIn('Bye',text)
                r['generation']['complete']=False
                self.assertIsNone(storage.compare(r))

if __name__=='__main__': unittest.main()
