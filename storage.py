"""Операции с локальной базой. Менеджер with фиксирует все изменения вместе."""
from pathlib import Path
from contextlib import contextmanager, closing
from io import BytesIO
import sqlite3
from hashlib import sha256
from pixels import Settings, read_image, png

ROOT = Path(__file__).resolve().parent


class Library:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.session() as con:
            con.executescript((ROOT/"schema.sql").read_text(encoding="utf-8"))
            self.palettes = {}
            for code,title in con.execute("SELECT code,title FROM palettes ORDER BY rowid"):
                colors = con.execute("SELECT hex FROM shades WHERE palette_code=? ORDER BY position",(code,))
                self.palettes[code] = (title,[c[0] for c in colors])

    @contextmanager
    def session(self):
        with closing(sqlite3.connect(self.path,timeout=5)) as con:
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA foreign_keys=ON")
            with con:
                yield con

    def save(self, title, source, name, opt, art, colors):
        if not colors:
            raise ValueError("Сохранение без цветов невозможно.")
        digest = sha256(source).hexdigest()
        with self.session() as con:
            row = con.execute("SELECT id FROM images WHERE sha256=?", (digest,)).fetchone()
            if row:
                key = row[0]
            else:
                img = read_image(BytesIO(source))
                key = con.execute("""INSERT INTO images(sha256,name,content,width,height)
                       VALUES(?,?,?,?,?)""",(digest, name, source, *img.size)).lastrowid
            project = con.execute("""INSERT INTO projects(title,image_id,palette_code,grid,
                       color_limit,brightness,contrast,dithering,preview)
                       VALUES(?,?,?,?,?,?,?,?,?)""",
                       (title.strip(),key,opt.palette_code,opt.grid,
                        opt.color_limit if opt.palette_code=="auto" else None,
                        opt.brightness,opt.contrast,int(opt.dithering),png(art))).lastrowid
            con.executemany("INSERT INTO colors VALUES(?,?,?)",
                            [(project,i,hex_code) for i,hex_code in enumerate(colors,1)])
            return project

    def projects(self):
        with self.session() as con:
            return con.execute("""SELECT p.id,p.title,p.grid,p.preview,p.created_at,
                  a.title AS palette,(SELECT COUNT(*) FROM colors WHERE project_id=p.id) AS n,
                  (SELECT COUNT(*) FROM exports WHERE project_id=p.id) AS downloads
                  FROM projects p JOIN palettes a ON p.palette_code=a.code ORDER BY p.id DESC""").fetchall()

    def load(self, key):
        with self.session() as con:
            r = con.execute("""SELECT p.*,i.content,i.name FROM projects p JOIN images i
                ON i.id=p.image_id WHERE p.id=?""",(key,)).fetchone()
            if not r:
                raise ValueError("Проект уже удалён.")
            opt = Settings(r["grid"],r["palette_code"],r["color_limit"] or 32,
                           r["brightness"],r["contrast"],bool(r["dithering"]))
            return r["content"],r["name"],opt,r["title"]

    def log(self, key, kind, scale):
        with self.session() as con:
            con.execute("INSERT INTO exports(project_id,format,scale) VALUES(?,?,?)",(key,kind,scale))

    def remove(self, key):
        with self.session() as con:
            row = con.execute("SELECT image_id FROM projects WHERE id=?",(key,)).fetchone()
            if row:
                con.execute("DELETE FROM projects WHERE id=?",(key,))
                con.execute("""DELETE FROM images WHERE id=? AND NOT EXISTS
                         (SELECT 1 FROM projects WHERE image_id=?)""",(row[0],row[0]))
