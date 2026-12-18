import json, random, shutil, subprocess, tempfile, unittest
from pathlib import Path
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
    def test_settings_unicode(self):
        p=self.folder/"settings.json"; e.save_json(p,{"t":"nhạc đêm"})
        self.assertEqual(e.load_json(p,{})["t"],"nhạc đêm")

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
        result=self.eng.render(job,cfg)
        self.assertTrue(job.output.is_file())
        clip=e.probe(job.output)
        self.assertLess(abs(clip.duration-job.duration),.12)
        self.ff(["-i",str(job.output),"-f","null","-"])
        return job,clip,result
    def test_fast_mix(self):
        self.assertTrue(e.fast_compatible(config(self.out,resolution="Original",fps="Original"),self.clips))
        _,clip,result=self.run_job(method="Fast Mix")
        self.assertEqual(result,"copy"); self.assertFalse(clip.audio)
    def test_music_duration(self):
        job,clip,result=self.run_job(method="CPU Render",use_music=True,duration_mode="music")
        self.assertTrue(clip.audio); self.assertEqual(job.output.name,"Bài nhạc.mp4")
    def test_loop_music_and_keep_original_silence(self):
        _,clip,_=self.run_job(method="CPU Render",use_music=True,mute=False,short_music="Loop")
        self.assertTrue(clip.audio)
    def test_no_music_original_audio(self):
        _,clip,_=self.run_job(method="CPU Render",mute=False)
        self.assertTrue(clip.audio)
    def test_mixed_resolutions(self):
        p=self.root/"different.mov"
        self.ff(["-f","lavfi","-i","color=yellow:s=640x360:r=24","-t","1","-c:v","libx264",str(p)])
        self.clips.append(e.probe(p))
        _,clip,result=self.run_job(method="CPU Render",seconds="7")
        self.assertEqual((clip.width,clip.height),(320,180))

if __name__=="__main__": unittest.main()
