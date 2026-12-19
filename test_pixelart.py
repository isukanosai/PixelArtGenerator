"""Запуск из папки проекта: python -m unittest -v"""
import unittest
import psycopg
import uuid
from server import connection_info
from tempfile import TemporaryDirectory
from io import BytesIO
from pathlib import Path
from PIL import Image, ImageColor
from pixels import Settings, convert, read_image, png, enlarge, stylesheet
from storage import Library, ROOT


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.server=connection_info(Path(cls.tmp.name))
        cls.dsn=cls.server.__enter__()
        cls.addClassCleanup(cls.server.__exit__,None,None,None)
        cls.raw=(ROOT/"lighthouse.png").read_bytes()
        cls.img=read_image(BytesIO(cls.raw))

    def setUp(self):
        name="px_test_"+uuid.uuid4().hex
        self.lib=Library(self.dsn,name)
        self.addCleanup(self.drop_test_schema)

    def drop_test_schema(self):
        with self.lib.session() as db:
            db.execute("DROP SCHEMA "+self.lib.schema+" CASCADE")

    def add(self,title="Маяк"):
        opt=Settings()
        return self.lib.save(title,self.raw,"Маяк.png",opt,*convert(self.img,opt))

    def counts(self):
        with self.lib.session() as db:
            return tuple(db.execute("SELECT COUNT(*) FROM "+t).fetchone()["count"]
                         for t in ("images","projects","colors","exports"))

    def test_formats(self):
        for fmt in ["PNG","JPEG","WEBP"]:
            f=BytesIO()
            self.img.convert("RGB").resize((46,80)).save(f,fmt)
            self.assertEqual(read_image(f).size,(46,80))

    def test_corrupt(self):
        with self.assertRaises(OSError):
            read_image(BytesIO(b"not an image"))

    def test_proportions(self):
        self.assertEqual(convert(self.img,Settings())[0].size,(96,64))
        self.assertEqual(convert(self.img.transpose(Image.Transpose.ROTATE_90),Settings())[0].size,(64,96))

    def test_limits(self):
        for n in [4,8,16,32]:
            im,colors=convert(self.img,Settings(grid=48,color_limit=n))
            self.assertTrue(1<=len(colors)<=n)
            self.assertEqual(im.size,(48,32))

    def test_bad_grid(self):
        for n in [0,11,161]:
            with self.assertRaises(ValueError):
                convert(self.img,Settings(grid=n))

    def test_transparency(self):
        im=Image.new("RGBA",(12,12))
        im.putpixel((1,2),(255,0,0,255))
        art,colors=convert(im,Settings(grid=12))
        self.assertEqual(colors,["#ff0000"])
        self.assertEqual(art.getpixel((0,0))[3],0)
        self.assertIn("8px 16px #ff0000",stylesheet(art,8))
        self.assertEqual(stylesheet(art,8).count("#"),1)

    def test_presets(self):
        for code,(_,seq) in self.lib.palettes.items():
            if seq:
                _,colors=convert(self.img,Settings(palette_code=code,dithering=True),seq)
                self.assertTrue(set(colors)<=set(seq))

    def test_scaling(self):
        art,_=convert(self.img,Settings())
        result=enlarge(art,8)
        self.assertEqual(result.size,(768,512))
        self.assertEqual(result.getpixel((15,15)),art.getpixel((1,1)))

    def test_versions(self):
        first=self.add()
        self.add("Вариант")
        self.assertEqual(self.counts()[:2],(1,2))
        content,name,opt,title=self.lib.load(first)
        self.assertEqual((content,opt,title),(self.raw,Settings(),"Маяк"))

    def test_rollback(self):
        with self.assertRaises(psycopg.IntegrityError):
            self.add(" ")
        self.assertEqual(self.counts(),(0,0,0,0))

    def test_foreign_keys(self):
        with self.assertRaises(psycopg.IntegrityError):
            self.lib.log(999,"PNG",8)

    def test_cascade(self):
        a,b=self.add(),self.add()
        self.lib.log(a,"PNG",8)
        self.lib.remove(a)
        self.assertEqual(self.counts(),(1,1,32,0))
        self.lib.remove(b)
        self.assertEqual(self.counts(),(0,0,0,0))


if __name__=="__main__":
    unittest.main()