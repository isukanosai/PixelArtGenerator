"""Сохранение версий и чтение галереи PostgreSQL."""
from pathlib import Path
from contextlib import contextmanager
from io import BytesIO
from hashlib import sha256
import re
import psycopg
from psycopg.rows import dict_row
from pixels import Settings, read_image, png

ROOT = Path(__file__).resolve().parent


class Library:
    def __init__(self, dsn, schema="pixelart"):
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,48}",schema):
            raise ValueError("Недопустимое имя схемы.")
        self.dsn,self.schema=dsn,schema
        with self.session() as db:
            ddl=(ROOT/"schema.sql").read_text(encoding="utf-8").replace("pixelart",schema)
            db.execute(ddl)
            self.palettes={}
            rows=db.execute("""SELECT code,title FROM palettes ORDER BY
                CASE code WHEN 'auto' THEN 1 WHEN 'sunset' THEN 2 WHEN 'ocean' THEN 3
                WHEN 'game' THEN 4 ELSE 5 END""").fetchall()
            for row in rows:
                key=row["code"]
                sequence=db.execute("SELECT hex FROM shades WHERE palette_code=%s ORDER BY position",(key,))
                self.palettes[key]=row["title"],[s["hex"] for s in sequence]

    @contextmanager
    def session(self):
        # Вся операция фиксируется или откатывается в одном подключении.
        with psycopg.connect(self.dsn,row_factory=dict_row) as db:
            db.execute("SET search_path TO "+self.schema+", public")
            yield db

    def save(self,title,source,name,opt,art,colors):
        if not colors:
            raise ValueError("Нет видимых цветов.")
        digest=sha256(source).hexdigest()
        with self.session() as db:
            row=db.execute("SELECT id FROM images WHERE sha256=%s",(digest,)).fetchone()
            if not row:
                img=read_image(BytesIO(source))
                row=db.execute("""INSERT INTO images(sha256,name,content,width,height)
                       VALUES(%s,%s,%s,%s,%s) ON CONFLICT(sha256) DO UPDATE
                       SET sha256=EXCLUDED.sha256 RETURNING id""",(digest,name,source,*img.size)).fetchone()
            key=db.execute("""INSERT INTO projects(title,image_id,palette_code,grid,
                         color_limit,brightness,contrast,dithering,preview)
                         VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                         (title.strip(),row["id"],opt.palette_code,opt.grid,
                          opt.color_limit if opt.palette_code=="auto" else None,
                          opt.brightness,opt.contrast,bool(opt.dithering),png(art))).fetchone()["id"]
            with db.cursor() as cur:
                cur.executemany("INSERT INTO colors VALUES(%s,%s,%s)",
                                [(key,i,c) for i,c in enumerate(colors,1)])
            return key

    def projects(self):
        with self.session() as db:
            return db.execute("""SELECT p.id,p.title,p.grid,p.preview,p.created_at,
                 a.title AS palette,(SELECT COUNT(*) FROM colors WHERE project_id=p.id) AS n,
                 (SELECT COUNT(*) FROM exports WHERE project_id=p.id) AS downloads
                 FROM projects p JOIN palettes a ON p.palette_code=a.code ORDER BY p.id DESC""").fetchall()

    def load(self,key):
        with self.session() as db:
            row=db.execute("""SELECT p.*,i.content,i.name FROM projects p JOIN images i
                    ON i.id=p.image_id WHERE p.id=%s""",(key,)).fetchone()
            if not row:
                raise ValueError("Проект уже удалён.")
            opt=Settings(row["grid"],row["palette_code"],row["color_limit"] or 32,
                         row["brightness"],row["contrast"],row["dithering"])
            return row["content"],row["name"],opt,row["title"]

    def log(self,key,kind,scale):
        with self.session() as db:
            db.execute("INSERT INTO exports(project_id,format,scale) VALUES(%s,%s,%s)",(key,kind,scale))

    def remove(self,key):
        with self.session() as db:
            row=db.execute("DELETE FROM projects WHERE id=%s RETURNING image_id",(key,)).fetchone()
            if row:
                db.execute("""DELETE FROM images WHERE id=%s AND NOT EXISTS
                           (SELECT 1 FROM projects WHERE image_id=%s)""",(row["image_id"],row["image_id"]))
