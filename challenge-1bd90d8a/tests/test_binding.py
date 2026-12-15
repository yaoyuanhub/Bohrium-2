"""Offline acceptance cases for explicitly selected measurements."""
from pathlib import Path
import sys,unittest,copy,tempfile
K=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(K/'scripts'))
import chart_tool as c
import author

class Binding(unittest.TestCase):
    def setUp(self):
        self.p=c.read(K/'examples/selection.json')
        for t in self.p['tables']:t['path']=str(K/t['path'])
        self.q=c.read(K/'examples/encoding.json')
        self.d=author.freeze(self.p)
    def test_omitted_and_blank(self):
        j,s=author.bind(self.d,self.q)
        z,w=j['series']
        self.assertEqual(z['gaps'],[dict(slot='visits|r3|hour',x=2,unit='h',observation=None)])
        self.assertEqual(w['gaps'][0]['observation'],'obs|r3|exposed')
        self.assertNotIn('obs|r3|exposed',j['cell_to_marks'])
        self.assertEqual(len(j['cell_to_marks']['obs|r1|hour']),2)
        self.assertEqual(c.audit(j)['status'],'pass')
        ids=c.byid(c.X.fromstring(c.draw(self.d,j,s)))
        for prefix in ('s9_reference','s7_exposed'):
            self.assertNotIn('mark_'+prefix+'_r2-segment',ids)
            self.assertIn('mark_'+prefix+'_r4-segment',ids)
        z['break_after']=[]
        with self.assertRaises(ValueError):c.validate(j)
    def test_no_interval_guess(self):
        self.q['series'][0]['sampling']={}
        j,s=author.bind(self.d,self.q)
        self.assertIn(b'mark_s9_reference_r2-segment',c.draw(self.d,j,s))
    def test_schedule_rejection(self):
        for times in (['r1','r1'],['r2','r1'],['r1','r2']):
            q=copy.deepcopy(self.q)
            q['series'][0]['sampling']['schedule']['row_ids']=times
            with self.assertRaises(ValueError):author.bind(self.d,q)
        self.p['tables'][1]['columns'][0]['unit']='min'
        with self.assertRaises(ValueError):author.bind(author.freeze(self.p),self.q)
    def test_binding(self):
        self.p['tables'][0]['columns'][1]['header']='exposed'
        with self.assertRaises(ValueError):author.freeze(self.p)
        self.q['series'][1].pop('sampling')
        with self.assertRaises(ValueError):author.bind(self.d,self.q)
    def test_raw(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'readings.csv'
            self.p['tables'][0]['path']=str(f)
            for raw in ('','1e999','NaN','1.000000000000000001','0.00'):
                f.write_bytes(('hour,reference,exposed\n0,'+raw+',1.2\n').encode())
                if raw not in ('','0.00'):
                    with self.assertRaises(ValueError):author.freeze(self.p)
                else:
                    v=author.freeze(self.p)['tables'][0]['rows'][0]['cells']['reference']
                    self.assertEqual((v['raw'],v['value']),(raw,0 if raw else None))
if __name__=='__main__':unittest.main()

