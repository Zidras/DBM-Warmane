from pathlib import Path
import unittest
from lupa.lua51 import LuaRuntime
def source(rel):return (Path(__file__).resolve().parents[1]/rel).read_text("utf-8-sig")

def scheduler():
    l=LuaRuntime(unpack_returned_tuples=True)
    l.execute('''now=0;frames={};M={};private={updateFunctions={},modSyncSpam={}}
      function private:NewModule()return M end
      function GetTime()return now end
      function CreateFrame(_,name)local f={shown=false};frames[name]=f
        function f:Hide()self.shown=false end;function f:Show()self.shown=true end
        function f:IsShown()return self.shown end;function f:SetScript(k,v)self[k]=v end;return f end
      table.wipe=function(t)for k in pairs(t)do t[k]=nil end end
      Errors={};function geterrorhandler()return function(e)Errors[#Errors+1]=e end end
      function tick()local f=frames.DBMScheduler;if f.OnUpdate then f.OnUpdate(f,.016)end end
    ''')
    l.eval('function(s)return assert(loadstring(s))("DBM-Core",private)end')(source('DBM-Core/modules/Scheduler.lua'));return l
class SchedulerBudgetTests(unittest.TestCase):
    def test_scheduler_zero_self_reschedule_runs_once_per_frame(self):
        l=scheduler();l.execute('''n=0;function again()n=n+1;M:Schedule(0,again)end
          M:Schedule(0,again);tick();assert(n==1);tick();assert(n==2)
          M:Unschedule(again);tick();assert(n==2 and not frames.DBMScheduler.shown)''')
    def test_scheduler_due_batch_preserves_order_nil_args_and_cancellation(self):
        l=scheduler();l.execute('''out={};local function add(i,x,y)assert(x==nil and y=="tail");out[#out+1]=i end
          for i=1,130 do M:Schedule(0,add,nil,i,nil,"tail")end
          tick();assert(#out==64)
          local st=frames.DBMScheduler.MortoizeStability;assert(st.callbacks==64 and st.maxBatch==64 and st.budgetYields==1)
          tick();assert(#out==128);tick();assert(#out==130)
          for i=1,130 do assert(out[i]==i)end
          function parent()M:Schedule(0,add,"owner",999,nil,"tail");M:Unschedule(add,"owner",999)end
          M:Schedule(0,parent);tick();tick();assert(#out==130)''')
    def test_scheduler_error_recovery_and_finite_delays(self):
        l=scheduler();l.execute('''local n=0
          M:Schedule(0,function()M:Schedule(0,function()n=n+1 end);error("synthetic")end)
          tick();assert(#Errors==1 and n==0);tick();assert(n==1)
          for _,v in ipairs({math.huge,-math.huge,"bad"})do assert(not pcall(M.Schedule,M,v,function()end))end
          assert(not pcall(M.Schedule,M,0/0,function()end))
          M:Schedule(-2,function()n=n+1 end);tick();assert(n==2)''')
    def test_scheduler_time_budget_defers_without_losing_tasks(self):
        # Native clock is modeled in milliseconds, independent from GetTime.
        l=LuaRuntime(unpack_returned_tuples=True)
        # Build a fresh scheduler with profiler available at module-load time.
        base=scheduler()
        setup='''now=0;prof=0;function GetTime()return now end
          function debugprofilestop()return prof end
          table.wipe=function(t)for k in pairs(t)do t[k]=nil end end
          M={};private={updateFunctions={},modSyncSpam={}};function private:NewModule()return M end
          function CreateFrame()F={};function F:Show()self.shown=true end;function F:Hide()self.shown=false end
          function F:IsShown()return self.shown end;function F:SetScript(k,v)self[k]=v end;return F end'''
        l.execute(setup);l.eval('function(s)return assert(loadstring(s))("DBM",private)end')(source('DBM-Core/modules/Scheduler.lua'))
        l.execute('''n=0;for i=1,4 do M:Schedule(0,function()n=n+1;prof=prof+1 end)end
          F.OnUpdate(F,.016);assert(n==2);F.OnUpdate(F,.016);assert(n==4)''')

if __name__=="__main__":unittest.main()
