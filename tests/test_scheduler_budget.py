"""Focused source replay of the Warmane scheduler; native timing is separate."""
from pathlib import Path
import unittest

from lupa.lua51 import LuaRuntime


def scheduler(source=None):
    runtime = LuaRuntime(unpack_returned_tuples=True)
    runtime.execute('''
        now=100; prof=0; errors={}; out={}; M={}
        private={updateFunctions={},modSyncSpam={expired=0}}
        function private:NewModule()return M end
        function GetTime()return now end
        function debugprofilestop()return prof end
        function geterrorhandler()return function(message)errors[#errors+1]=message end end
        function table.wipe(t)for key in pairs(t)do t[key]=nil end end
        function CreateFrame()
            F={shown=false}
            function F:Hide()self.shown=false end
            function F:Show()self.shown=true end
            function F:IsShown()return self.shown end
            function F:SetScript(key,value)self[key]=value end
            return F
        end
        function tick(elapsed)if F.OnUpdate then F.OnUpdate(F,elapsed or .016)end end
        function record(value)out[#out+1]=value end
    ''')
    source = source if source is not None else (Path(__file__).resolve().parents[1] / 'DBM-Core/modules/Scheduler.lua').read_text('utf-8-sig')
    runtime.eval('function(s)return assert(loadstring(s))("DBM-Core",private)end')(source)
    return runtime


def values(table):
    return [table[i] for i in range(1,len(table)+1)]


class SchedulerFailsafeTests(unittest.TestCase):
    def test_idle_and_module_only_lifecycle(self):
        lua=scheduler()
        lua.execute('''assert(not F.shown and F.OnUpdate==nil)
            M:StartScheduler();tick();assert(not F.shown and F.OnUpdate==nil)
            mod={Options={Enabled=true}};calls=0
            private.updateFunctions[mod]=function()calls=calls+1 end
            M:StartScheduler();tick();assert(calls==1 and F.shown)
            private.updateFunctions[mod]=nil;tick();assert(not F.shown and F.OnUpdate==nil)''')

    def test_zero_delay_chain_stays_in_current_update(self):
        lua=scheduler()
        lua.execute('''mod={Options={Enabled=true}}
            private.updateFunctions[mod]=function()record('module')end
            M:Schedule(0,function()record('A');M:Schedule(0,function()record('B')end)end)
            tick()''')
        self.assertEqual(['A','B','module'],values(lua.globals().out))

    def test_normal_and_limit_boundaries(self):
        for count in (1,64,65,1023,1024,1025):
            with self.subTest(count=count):
                lua=scheduler();lua.globals().count=count
                lua.execute('''for i=1,count do M:Schedule(0,record,nil,i)end;tick()''')
                self.assertEqual(list(range(1,min(count,1024)+1)),values(lua.globals().out))
                self.assertEqual(1 if count>1024 else 0,len(lua.globals().errors))
                self.assertEqual(count>1024,lua.globals().F.shown)
                lua.execute('tick()')
                self.assertEqual(list(range(1,count+1)),values(lua.globals().out))
                self.assertFalse(lua.globals().F.shown)

    def test_profiler_cost_does_not_defer_a_normal_batch(self):
        lua=scheduler()
        lua.execute('''done=0;for i=1,10 do M:Schedule(0,function()done=done+1;prof=prof+.75 end)end;tick()''')
        self.assertEqual(10,lua.globals().done)
        self.assertEqual(0,len(lua.globals().errors))

    def test_elapsed_and_cleanup_survive_overload_episodes(self):
        lua=scheduler()
        lua.execute('''mod={Options={Enabled=true}};elapsedValues={};done=0
            private.updateFunctions[mod]=function(_,elapsed)elapsedValues[#elapsedValues+1]=elapsed end
            function batch(n)for i=1,n do M:Schedule(0,function()done=done+1 end,17)end end
            batch(2050);tick(.02)
            first=done;firstErrors=#errors;cleaned=private.modSyncSpam.expired==nil
            tick(.03);second=done;secondErrors=#errors
            tick(.04);third=done;thirdErrors=#errors
            batch(1025);tick(.05);fourth=done;fourthErrors=#errors;tick(.06)''')
        self.assertEqual([1024,2048,2050,3074,3075],[lua.globals()[key] for key in ('first','second','third','fourth','done')])
        self.assertEqual([1,1,1,2,2],[lua.globals()[key] for key in ('firstErrors','secondErrors','thirdErrors','fourthErrors')]+[len(lua.globals().errors)])
        self.assertTrue(lua.globals().cleaned)
        self.assertEqual([.02,.03,.04,.05,.06],values(lua.globals().elapsedValues))
        self.assertIn('1024-task',lua.globals().errors[1])

    def test_future_task_after_exact_limit_is_not_an_overload(self):
        lua=scheduler()
        lua.execute('''done=0;function job()done=done+1 end
            for i=1,1024 do M:Schedule(0,job)end;M:Schedule(1,job);tick()
            assert(done==1024 and #errors==0 and F.shown)
            now=101;tick();assert(done==1025 and #errors==0 and not F.shown)''')

    def test_self_reschedule_stops_at_limit_and_can_be_cancelled(self):
        lua=scheduler()
        lua.execute('''debug.sethook(function()error('test instruction limit exceeded')end,'',1000000)
            done=0;function again()done=done+1;M:Schedule(0,again)end
            M:Schedule(0,again);tick();assert(done==1024 and #errors==1 and F.shown)
            tick();assert(done==2048 and #errors==1)
            M:Unschedule(again);tick();assert(done==2048 and not F.shown)
            M:Schedule(0,again);tick();assert(done==3072 and #errors==2)
            M:Unschedule(again);tick();debug.sethook()''')

    def test_fifo_survives_heap_rebuild_and_cached_table_reuse(self):
        lua=scheduler()
        lua.execute('''ownerA={};ownerB={}
            for i=1,10 do M:Schedule(0,record,i%2==0 and ownerB or ownerA,i)end
            M:Unschedule(record,ownerB);tick()
            for i=11,20 do M:Schedule(0,record,nil,i)end;tick()''')
        self.assertEqual([1,3,5,7,9]+list(range(11,21)),values(lua.globals().out))

    def test_nil_arguments_and_owner_prefix_cancellation(self):
        lua=scheduler()
        lua.execute('''ownerA={};ownerB={};wideArgs={}
            function job(a,b,c)assert(select('#',a,b,c)==3 and b==nil and c=='tail');record(a)end
            M:Schedule(0,job,ownerA,1,nil,'tail')
            M:Schedule(0,job,ownerA,2,nil,'tail')
            M:Schedule(0,job,ownerB,2,nil,'tail')
            M:Unschedule(job,ownerA,2,nil)
            M:Schedule(0,function(...)wideCount=select('#',...);wideArgs={...}end,nil,1,nil,3,nil,5,nil)
            tick()
            M:Schedule(0,function()M:Schedule(0,job,ownerA,3,nil,'tail');M:Unschedule(job,ownerA,3)end)
            tick()''')
        self.assertEqual([1,2],values(lua.globals().out))
        self.assertEqual(6,lua.globals().wideCount)
        self.assertEqual([1,None,3,None,5,None],[lua.globals().wideArgs[i] for i in range(1,7)])
        lua.execute('M:Schedule(0,record,nil,99);M:Unschedule();tick()')
        self.assertEqual([1,2],values(lua.globals().out))

    def test_snapshot_time_and_negative_delays_keep_original_semantics(self):
        lua=scheduler()
        lua.execute('''M:Schedule(0,record,nil,'zero');M:Schedule(-2,record,nil,'negative')
            tick();M:Schedule(0,function()record('A');now=now+.1;M:Schedule(0,record,nil,'B')end)
            tick();first=table.concat(out,',');tick()''')
        self.assertEqual('negative,zero,A',lua.globals().first)
        self.assertEqual(['negative','zero','A','B'],values(lua.globals().out))

    def test_callback_errors_keep_original_propagation(self):
        lua=scheduler()
        lua.execute('''M:Schedule(0,function()M:Schedule(0,record,nil,'child');error('synthetic task failure')end)
            M:Schedule(0,record,nil,'other');ok,message=pcall(tick);before=#out;tick()''')
        self.assertFalse(lua.globals().ok)
        self.assertIn('synthetic task failure',lua.globals().message)
        self.assertEqual(0,lua.globals().before)
        self.assertEqual(['other','child'],values(lua.globals().out))
        self.assertEqual(0,len(lua.globals().errors))

    def test_countdown_payload_and_boundary_delays(self):
        for duration,expected in [(1,[]),(2,[1]),(3,[2,1]),(None,[3,2,1])]:
            with self.subTest(duration=duration):
                lua=scheduler();lua.globals().duration=duration
                lua.execute('''prototype={};owner={}
                    function announce(proto,index,tag,tail)
                        assert(proto==prototype and tag=='tag' and tail==nil);record(index)
                    end
                    M:ScheduleCountdown(duration,nil,announce,owner,prototype,'tag',nil)
                    for i=1,5 do now=100+i;tick()end''')
                self.assertEqual(expected,values(lua.globals().out))

    def test_zone_name_and_id_and_update_intervals(self):
        lua=scheduler()
        lua.execute('''DBM={GetCurrentArea=function()return 631 end,GetCurrentAreaName=function()return 'Icecrown Citadel'end}
            M:UpdateZone();called={};accumulated={}
            function attach(key,enabled,zones)
                local mod={Options={Enabled=enabled},zones=zones,updateInterval=.05}
                private.updateFunctions[mod]=function(_,elapsed)called[key]=(called[key]or 0)+1;accumulated[key]=elapsed end
            end
            attach('id',true,{[631]=true});attach('name',true,{['Icecrown Citadel']=true})
            attach('all',true);attach('disabled',false);attach('wrong',true,{[1]=true})
            M:StartScheduler();tick(.02);assert(next(called)==nil);tick(.03)''')
        for key in ('id','name','all'):
            self.assertEqual(1,lua.globals().called[key])
            self.assertAlmostEqual(.05,lua.globals().accumulated[key])
        for key in ('disabled','wrong'):
            self.assertIsNone(lua.globals().called[key])


if __name__ == '__main__':
    unittest.main()
