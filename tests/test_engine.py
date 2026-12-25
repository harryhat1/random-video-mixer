import json, random, shutil, subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from rvm import engine as e

def config(folder,**kw): return {**e.DEFAULTS,"output":str(folder),"use_music":False,"duration_mode":"custom","minutes":"0","seconds":"5",**kw}

class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.folder=Path(self.temp.name)
        self.clips=[e.Clip(self.folder/f"clip_{i}.mp4",2,320,180,30) for i in range(5)]
    def tearDown(self): self.temp.cleanup()
    def test_exact_plan_and_no_consecutive(self):
        j=e.plan_jobs(self.clips,[],config(self.folder,seconds="13",random_mode="Normal"),seed=4)[0]
        self.assertAlmostEqual(sum(x.duration for x in j.segments),13)
        self.assertTrue(all(a.clip!=b.clip for a,b in zip(j.segments,j.segments[1:])))
    def test_music_batch_unique_and_names(self):
        songs=[e.Clip(self.folder/"Bài A.mp3",4),e.Clip(self.folder/"Bài B.wav",4)]
        jobs=e.plan_jobs(self.clips,songs,config(self.folder,use_music=True,duration_mode="music",random_mode="Unique"),seed=3)
        self.assertEqual([j.output.name for j in jobs],["Bài A.mp4","Bài B.mp4"])
        self.assertEqual(len({s.clip.path for j in jobs for s in j.segments}),4)
    def test_smart_usage(self):
        usage={str(x.path):200 for x in self.clips[:-1]}
        job=e.plan_jobs(self.clips,[],config(self.folder,seconds="1"),usage,seed=1)[0]
        self.assertEqual(job.segments[0].clip,self.clips[-1])
    def test_insufficient(self):
        with self.assertRaises(e.MixerError): e.plan_jobs(self.clips,[],config(self.folder,seconds="20",repeat=False))
    def test_no_overwrite(self):
        (self.folder/"Video_001.mp4").touch()
        job=e.plan_jobs(self.clips,[],config(self.folder),seed=1)[0]
        self.assertEqual(job.output.name,"Video_001_01.mp4")
    def test_single_source_repeat(self):
        j=e.plan_jobs(self.clips[:1],[],config(self.folder),seed=1)[0]
        self.assertEqual(len(j.segments),3)
    def test_custom_names_without_music(self):
        cfg=config(self.folder,name_mode="Custom",custom_names="First\n\nBài thứ hai.mp4\n  Third  ",count="8",prefix="01. ",suffix=" (Remix)")
        jobs=e.plan_jobs(self.clips,[],cfg,seed=1)
        self.assertEqual([j.output.name for j in jobs],["01. First (Remix).mp4","01. Bài thứ hai (Remix).mp4","01. Third (Remix).mp4"])
        self.assertTrue(all(j.music is None and j.duration==5 for j in jobs))
    def test_affix_exact_spacing_and_characters(self):
        cfg=config(self.folder,name_mode="Custom",custom_names="Tên",prefix="  01_",suffix="~  ")
        job=e.plan_jobs(self.clips,[],cfg,seed=1)[0]
        self.assertEqual(job.output.name,"  01_Tên~  .mp4")
        self.assertEqual(e.safe_name("A/B: C"),"A_B_ C")
    def test_custom_names_with_music_and_mismatch(self):
        songs=[e.Clip(self.folder/"A.mp3",4),e.Clip(self.folder/"B.wav",6)]
        cfg=config(self.folder,use_music=True,duration_mode="music",name_mode="Custom",custom_names="One\nTwo")
        jobs=e.plan_jobs(self.clips,songs,cfg,seed=1)
        self.assertEqual([(j.music,j.duration,j.output.name) for j in jobs],[(songs[0],4,"One.mp4"),(songs[1],6,"Two.mp4")])
        with self.assertRaises(e.MixerError): e.output_specs(songs,{**cfg,"custom_names":"Only one"})
        with self.assertRaises(e.MixerError): e.output_specs([],{**cfg,"use_music":False,"custom_names":"\n  "})
    def test_auto_count_and_duplicate_names(self):
        jobs=e.plan_jobs(self.clips,[],config(self.folder,count="3",name_mode="Auto",prefix="Mix "),seed=1)
        self.assertEqual([j.output.name for j in jobs],["Mix Video_001.mp4","Mix Video_002.mp4","Mix Video_003.mp4"])
        jobs=e.plan_jobs(self.clips,[],config(self.folder,name_mode="Custom",custom_names="Name\nName"),seed=1)
        self.assertEqual([j.output.name for j in jobs],["Name.mp4","Name_01.mp4"])
    def test_migrate_legacy_settings(self):
        cfg=e.normalize_config({"use_music":False,"naming":"Prefix","prefix":"Intro ","suffix":"Unused","theme":"Light","accent":"Teal"})
        self.assertEqual((cfg["name_mode"],cfg["prefix"],cfg["suffix"],cfg["theme"],cfg["accent"]),("Auto","Intro ","","Light","Emerald"))
        self.assertEqual(cfg["duration_mode"],"custom")
        self.assertEqual(e.normalize_config({**cfg,"accent":"Blue"})["accent"],"Blue")
    def test_settings_unicode(self):
        p=self.folder/"settings.json"; e.save_json(p,{"t":"nhạc đêm"})
        self.assertEqual(e.load_json(p,{})["t"],"nhạc đêm")

class FrameTests(unittest.TestCase):
    def test_frame_mode_defaults_and_selection(self):
        self.assertEqual(e.normalize_config({})["frame_mode"],"Fit")
        self.assertEqual(e.normalize_config({"frame_mode":"bad"})["frame_mode"],"Fit")
        def pick(mode,w,h,rot=0): return e.frame_mode_for({"frame_mode":mode},e.Clip(Path("x"),1,w,h,30,rotation=rot),1920,1080)
        self.assertEqual(pick("Blur",2560,1080),"Blur")
        self.assertEqual(pick("Fill",2560,1080),"Fill")
        self.assertEqual(pick("Blur",1280,720),"Fit")
        self.assertEqual(pick("Fill",1080,1920,-90),"Fit")
        self.assertEqual(pick("Blur",854,480),"Fill")
    def test_publish_never_overwrites(self):
        with tempfile.TemporaryDirectory() as td:
            a,b=Path(td)/"a",Path(td)/"b"; a.write_text("new"); b.write_text("old")
            with self.assertRaises(FileExistsError): e.publish(a,b)
            self.assertEqual(b.read_text(),"old")
            b.unlink(); e.publish(a,b)
            self.assertEqual(b.read_text(),"new"); self.assertFalse(a.exists())

class ProbeCacheTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name)
        self.files=[self.root/f"{i:02}.mp4" for i in range(20)]
        for p in self.files: p.write_bytes(b"x")
        self.calls=[]
    def tearDown(self): self.temp.cleanup()
    def fake(self,path,kind="video"):
        self.calls.append(path)
        if path.name=="03.mp4": raise e.MixerError("bad file")
        return e.Clip(path,2.5,320,180,30.0,("h264",None,30),True,-90)
    def test_order_errors_reuse_and_change(self):
        store=self.root/"probe.json"; seen=[]
        with patch.object(e,"probe",side_effect=self.fake):
            clips,bad=e.ProbeCache(store).many(self.files,progress=lambda d,t:seen.append((d,t)))
            self.assertEqual([c.path for c in clips],[p for p in self.files if p.name!="03.mp4"])
            self.assertEqual(bad,[(self.files[3],"bad file")]); self.assertEqual(seen[-1],(20,20))
            self.calls.clear(); again,_=e.ProbeCache(store).many(self.files)
            self.assertEqual(again,clips); self.assertEqual(self.calls,[self.files[3]])
            self.files[5].write_bytes(b"changed"); self.calls.clear()
            e.ProbeCache(store).many(self.files)
            self.assertEqual(set(self.calls),{self.files[3],self.files[5]})
    def test_cancel_and_damaged_store(self):
        store=self.root/"probe.json"; store.write_text('{"version":1,"items":{"video|'+self.files[0].as_posix()+'":5}}')
        with patch.object(e,"probe",side_effect=self.fake):
            self.assertEqual(len(e.ProbeCache(store).many(self.files[:2])[0]),2)
            with self.assertRaises(e.Cancelled): e.ProbeCache().many(self.files,cancelled=lambda:True)

class QueueTimingTests(unittest.TestCase):
    def test_estimate_current_and_later_jobs(self):
        q=e.QueueTiming({0:100,1:200},0)
        q.begin(0,0); q.method(0,"h264_qsv",0)
        self.assertIsNone(q.forecast(0)[0])
        q.step(0,.5)
        remaining,rows=q.forecast(10)
        self.assertAlmostEqual(remaining,50)
        self.assertEqual(rows[0],(20,10)); self.assertEqual(rows[1],(40,50))
        self.assertEqual(q.complete(0,20,True),20)
        q.begin(1,20); q.method(1,"h264_qsv",20)
        self.assertAlmostEqual(q.forecast(20)[0],40)
    def test_fallback_resets_progress_and_rate(self):
        q=e.QueueTiming({0:100,1:200},0)
        q.begin(0,0); q.method(0,"h264_qsv",0); q.step(0,.5)
        q.method(0,"libx264",10)
        self.assertEqual(q.progress,0)
        self.assertIsNone(q.forecast(10)[0])
        q.step(0,.25)
        self.assertAlmostEqual(q.forecast(20)[0],110)
        self.assertEqual(q.complete(0,50,True),50)
    def test_pause_excluded_from_rate_included_in_elapsed(self):
        q=e.QueueTiming({0:100},0)
        q.begin(0,0); q.method(0,"copy",0); q.step(0,.5)
        q.set_paused(True,10)
        self.assertAlmostEqual(q.forecast(70)[0],10)
        q.set_paused(False,70)
        self.assertEqual(q.complete(0,80,True),80)
        q.finish(80)
        self.assertEqual(q.elapsed(200),80); self.assertEqual(q.forecast(200),(0.,{}))
    def test_error_does_not_supply_speed_sample(self):
        q=e.QueueTiming({0:100,1:200},0)
        q.begin(0,0); q.method(0,"libx264",0); q.step(0,.3)
        self.assertEqual(q.complete(0,10,False),10)
        self.assertIsNone(q.forecast(10)[0])
    def test_encoder_callback_and_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); clip=e.Clip(root/"source.mp4",5,320,180,30)
            job=e.Job(None,5,root/"out.mp4",[e.Segment(clip,5)])
            enc=e.Engine(root/"cache")
            cfg=config(root,resolution="Original",fps="Original",method="Auto")
            trace=[]
            def attempt(seg,cfg,encoder,shape,work,progress):
                if encoder=="h264_qsv": raise e.MixerError("GPU test error")
                p=work/"prepared.mp4"; p.touch(); return p
            def run(args,seconds,progress):
                Path(args[-1]).write_bytes(b"fake video")
                progress(1)
            with patch.object(enc,"choose",side_effect=lambda cfg,clips:"h264_qsv" if cfg["method"]=="Auto" else "libx264"), patch.object(enc,"prepared",side_effect=attempt), patch.object(enc,"run",side_effect=run), patch.object(e,"probe",return_value=clip):
                self.assertEqual(enc.render(job,cfg,on_encoder=trace.append),"libx264")
            self.assertEqual(trace,["h264_qsv","libx264"])

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"requires FFmpeg")
class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name)
        self.out=self.root/"out"; self.out.mkdir()
        for i,color in enumerate(("red","blue","green")):
            self.ff(["-f","lavfi","-i",f"color={color}:s=320x180:r=30","-t","2","-c:v","libx264","-pix_fmt","yuv420p","-bf","0",str(self.root/f"clip {i}.mp4")])
        self.ff(["-f","lavfi","-i","sine=frequency=440:sample_rate=48000","-t","3.4",str(self.root/"Bài nhạc.wav")])
        self.clips=[e.probe(p) for p in sorted(self.root.glob("*.mp4"))]
        self.song=e.probe(self.root/"Bài nhạc.wav","audio")
        self.eng=e.Engine(self.root/"cache")
    def tearDown(self): self.temp.cleanup()
    def ff(self,args): subprocess.run(["ffmpeg","-v","error","-y",*args],check=True,capture_output=True)
    def run_job(self,**kwargs):
        cfg=config(self.out,resolution="Original",fps="Original",**kwargs)
        job=e.plan_jobs(self.clips,[self.song],cfg,seed=1)[0]
        encoders=[]
        result=self.eng.render(job,cfg,on_encoder=encoders.append)
        self.assertEqual(encoders[-1],result)
        self.assertTrue(job.output.is_file())
        clip=e.probe(job.output)
        self.assertLess(abs(clip.duration-job.duration),.12)
        self.ff(["-i",str(job.output),"-f","null","-"])
        return job,clip,result
    def test_fast_mix(self):
        self.assertTrue(e.fast_compatible(config(self.out,resolution="Original",fps="Original"),self.clips))
        _,clip,result=self.run_job(method="Fast Mix")
        self.assertEqual(result,"copy"); self.assertFalse(clip.audio)
    def test_batch_custom_names_no_music(self):
        cfg=config(self.out,resolution="Original",fps="Original",method="CPU Render",name_mode="Custom",custom_names="One\nTwo",prefix="Mix ",suffix=" (HD)")
        jobs=e.plan_jobs(self.clips,[],cfg,seed=2)
        for job in jobs:
            self.eng.render(job,cfg)
            self.assertTrue(job.output.is_file())
            clip=e.probe(job.output)
            self.assertFalse(clip.audio)
            self.assertLess(abs(clip.duration-5),.12)
        self.assertEqual([j.output.name for j in jobs],["Mix One (HD).mp4","Mix Two (HD).mp4"])
    def test_music_duration(self):
        job,clip,result=self.run_job(method="CPU Render",use_music=True,duration_mode="music")
        self.assertTrue(clip.audio); self.assertEqual(job.output.name,"Bài nhạc.mp4")
    def test_loop_music_and_keep_original_silence(self):
        _,clip,_=self.run_job(method="CPU Render",use_music=True,mute=False,short_music="Loop")
        self.assertTrue(clip.audio)
    def test_no_music_original_audio(self):
        _,clip,_=self.run_job(method="CPU Render",mute=False)
        self.assertTrue(clip.audio)
    def test_ultrawide_frame_modes(self):
        p=self.root/"wide.mp4"
        self.ff(["-f","lavfi","-i","color=red:s=1280x540:r=30","-t","2","-c:v","libx264","-pix_fmt","yuv420p",str(p)])
        self.clips=[e.probe(p)]
        def red(job,y):
            r=subprocess.run(["ffmpeg","-v","error","-ss","0.5","-i",str(job.output),"-frames:v","1","-f","rawvideo","-pix_fmt","rgb24","-"],check=True,capture_output=True)
            return r.stdout[(y*1280+640)*3]
        # One cache for all modes: each must keep its own prepared clip.
        for mode,filled in (("Fit",False),("Fill",True),("Blur",True)):
            cfg=config(self.out,resolution="720p",fps="30",method="CPU Render",frame_mode=mode,prefix=mode)
            job=e.plan_jobs(self.clips,[],cfg,seed=1)[0]; self.eng.render(job,cfg)
            clip=e.probe(job.output)
            self.assertEqual((clip.width,clip.height),(1280,720))
            self.assertLess(abs(clip.duration-5),.12)
            self.assertGreater(red(job,360),200)
            for y in (10,709): self.assertEqual(red(job,y)>200,filled,(mode,y))
        self.assertEqual(len(list(self.out.iterdir())),3)
    def test_mixed_resolutions(self):
        p=self.root/"different.mov"
        self.ff(["-f","lavfi","-i","color=yellow:s=640x360:r=24","-t","1","-c:v","libx264",str(p)])
        self.clips.append(e.probe(p))
        _,clip,result=self.run_job(method="CPU Render",seconds="7")
        self.assertEqual((clip.width,clip.height),(320,180))

if __name__=="__main__": unittest.main()
