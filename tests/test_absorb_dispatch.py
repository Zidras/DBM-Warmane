from pathlib import Path
import unittest
from lupa.lua51 import LuaRuntime
SOURCE='DBM-Core/Libs/SpecializedAbsorbs-1.0/SpecializedAbsorbs-1.0.lua'
class AbsorbDispatchTests(unittest.TestCase):
 def test_guid_resolves_before_getter_and_finite_values_are_preserved(self):
  l=self.runtime();l.execute("assert(dispatch(function(u)assert(u=='raid1');return 123 end,'id','untrusted-name')==123);assert(dispatch(function()return 0 end,'id')==0)")
 def test_invalid_guid_stale_unit_and_getter_results_are_rejected(self):
  l=self.runtime();l.execute("""local calls=0
   local function forbiddenGetter()calls=calls+1;error('must not query')end
   for _,guid in ipairs({'','other'})do assert(dispatch(forbiddenGetter,guid)==0 and calls==0)end
   assert(dispatch(nil,'id')==0 and dispatch(forbiddenGetter,nil)==0 and calls==0)
   for _,v in ipairs({-1,math.huge,-math.huge,'bad',false})do assert(dispatch(function()return v end,'id')==0)end
   assert(dispatch(function()return 0/0 end,'id')==0);assert(dispatch(function()return nil end,'id')==0);assert(dispatch(function()error('getter failure')end,'id')==0)
   UnitExists=function()return false end;assert(dispatch(forbiddenGetter,'id')==0 and calls==0)
  """)
 def runtime(self):
  s=(Path(__file__).resolve().parents[1]/SOURCE).read_text('utf-8-sig');a=s.index('local function UnitDispatch(');b=s.index('\nend',a)+4;l=LuaRuntime();l.execute("function GetUnitId()return 'raid1'end;function UnitExists()return true end;function UnitGUID()return 'id'end");l.execute(s[a:b]+'\ndispatch=UnitDispatch');return l
if __name__=='__main__':unittest.main()
