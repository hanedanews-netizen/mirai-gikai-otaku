import unittest
from petition_records import diagnose, BASIC, FAILED, CONFLICT, JOINT, EMPTY

class Coverage(unittest.TestCase):
 def test_basic_requires_explicit_evidence(self):
  c=dict(level='basic',sessions=0,speeches=0)
  self.assertEqual(diagnose(None,c,None,None),BASIC)
  for other in ({},dict(c,events=True),dict(c,speeches=1),dict(c,joint=True)):
   self.assertEqual(diagnose(None,other,None,None),CONFLICT)
 def test_failure_and_recovery(self):
  c=dict(level='minutes',revision='rev')
  def check(v):return diagnose('file',c,'rev',v)
  self.assertEqual(check(None),FAILED)
  self.assertEqual(diagnose('file',c,'old',None),CONFLICT)
  self.assertEqual(check(['rev',0,'','',False,False]),EMPTY)
  self.assertEqual(check(['rev',1,'','',True,True]),JOINT)
  self.assertEqual(check(['rev',1,'','',True,False]),'一括審査')
  self.assertEqual(check(['rev',1,'','',False,False]),'発言確認')
