PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS images(
 id INTEGER PRIMARY KEY,
 sha256 TEXT NOT NULL UNIQUE CHECK(length(sha256)=64),
 name TEXT NOT NULL,
 content BLOB NOT NULL,
 width INTEGER NOT NULL CHECK(width BETWEEN 1 AND 8192),
 height INTEGER NOT NULL CHECK(height BETWEEN 1 AND 8192)
);
CREATE TABLE IF NOT EXISTS palettes(
 code TEXT PRIMARY KEY NOT NULL,
 title TEXT NOT NULL UNIQUE
);
INSERT OR IGNORE INTO palettes VALUES
 ('auto','Из изображения'),
 ('sunset','Закат'),
 ('ocean','Океан'),
 ('game','Портативная консоль'),
 ('mono','Графит');
CREATE TABLE IF NOT EXISTS shades(
 palette_code TEXT NOT NULL REFERENCES palettes(code) ON DELETE CASCADE,
 position INTEGER NOT NULL CHECK(position BETWEEN 1 AND 32),
 hex TEXT NOT NULL CHECK(length(hex)=7 AND substr(hex,1,1)='#' AND substr(hex,2) NOT GLOB '*[^0-9a-fA-F]*'),
 PRIMARY KEY(palette_code,position),
 UNIQUE(palette_code,hex)
);
INSERT OR IGNORE INTO shades VALUES
 ('sunset',1,'#1d163a'),
 ('sunset',2,'#492563'),
 ('sunset',3,'#a14378'),
 ('sunset',4,'#e85a66'),
 ('sunset',5,'#ff914d'),
 ('sunset',6,'#ffca72'),
 ('sunset',7,'#ffe4ab'),
 ('sunset',8,'#fff7db'),
 ('ocean',1,'#091733'),
 ('ocean',2,'#102960'),
 ('ocean',3,'#164f88'),
 ('ocean',4,'#177c9f'),
 ('ocean',5,'#24adb1'),
 ('ocean',6,'#6adbc2'),
 ('ocean',7,'#c2f4d2'),
 ('ocean',8,'#fff6cf'),
 ('game',1,'#122e32'),
 ('game',2,'#346252'),
 ('game',3,'#86aa56'),
 ('game',4,'#dbed8c'),
 ('mono',1,'#10121c'),
 ('mono',2,'#353744'),
 ('mono',3,'#565966'),
 ('mono',4,'#777c8c'),
 ('mono',5,'#a0a5b2'),
 ('mono',6,'#c1c5d0'),
 ('mono',7,'#e0e1e6'),
 ('mono',8,'#ffffff');
CREATE TABLE IF NOT EXISTS projects(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 title TEXT NOT NULL CHECK(length(trim(title)) BETWEEN 1 AND 60),
 image_id INTEGER NOT NULL REFERENCES images(id) ON DELETE RESTRICT,
 palette_code TEXT NOT NULL REFERENCES palettes(code) ON DELETE RESTRICT,
 grid INTEGER NOT NULL CHECK(grid BETWEEN 12 AND 160),
 color_limit INTEGER CHECK((palette_code='auto' AND color_limit IS NOT NULL AND color_limit IN (4,8,16,32)) OR (palette_code<>'auto' AND color_limit IS NULL)),
 brightness INTEGER NOT NULL CHECK(brightness BETWEEN -50 AND 50),
 contrast INTEGER NOT NULL CHECK(contrast BETWEEN -50 AND 50),
 dithering INTEGER NOT NULL CHECK(dithering IN (0,1)),
 preview BLOB NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS colors(
 project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
 position INTEGER NOT NULL CHECK(position BETWEEN 1 AND 32),
 hex TEXT NOT NULL CHECK(length(hex)=7 AND substr(hex,1,1)='#' AND substr(hex,2) NOT GLOB '*[^0-9a-fA-F]*'),
 PRIMARY KEY(project_id,position),
 UNIQUE(project_id,hex)
);
CREATE TABLE IF NOT EXISTS exports(
 id INTEGER PRIMARY KEY,
 project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
 format TEXT NOT NULL CHECK(format IN ('PNG','CSS')),
 scale INTEGER NOT NULL CHECK(scale IN (1,2,4,8,12,16)),
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_project_image ON projects(image_id);
CREATE INDEX IF NOT EXISTS ix_project_palette ON projects(palette_code);
CREATE INDEX IF NOT EXISTS ix_export_project ON exports(project_id);