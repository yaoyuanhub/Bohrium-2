import unittest,sys
from pathlib import Path
K=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(K/'scripts'))
import chart_tool as c
class Lesson(unittest.TestCase):
    def setUp(self):
        self.d,self.j,self.s=[c.read(K/'examples'/('demo-'+n+'.json')) for n in ['data','map','style']]
    def test_synthetic_boundary(self):
        with self.assertRaises(ValueError):c.validate(self.j,hashes=True)
    def test_chart(self):
        b=c.draw(self.d,self.j,self.s)
        self.assertEqual(b,c.draw(self.d,self.j,self.s))
        self.assertEqual(c.recover(self.d,self.j,self.s,b)['status'],'pass')
        self.assertEqual(c.lookup(self.j,'row','T|R1')['frozen_rows'][0]['cells']['alpha']['raw'],'1.80')
    def test_stale(self):
        self.j['cell_to_marks'].clear()
        with self.assertRaises(ValueError):c.validate(self.j)
    def test_json(self):
        for s in ['1e999','NaN','{"a":1,"a":0}']:
            with self.assertRaises(ValueError):c.parse(s)
if __name__=='__main__':unittest.main()
