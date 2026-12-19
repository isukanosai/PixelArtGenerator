"""Запуск PostgreSQL для редактора либо подключение к серверу пользователя."""
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import time
import sys
import tempfile

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo


def binary_dir():
    base = Path(sys.executable if getattr(sys,"frozen",False) else __file__).resolve().parent
    override = os.getenv("PIXELART_PG_BIN")
    candidates = ([Path(override)] if override else []) + [
        base/"PostgreSQL"/"bin",base.parent/"PostgreSQL"/"bin"]
    if shutil.which("pg_ctl"):
        candidates.append(Path(shutil.which("pg_ctl")).parent)
    if os.name=="nt":
        candidates.extend(sorted((Path(os.getenv("ProgramFiles","C:/Program Files"))/"PostgreSQL").glob("*/bin"),reverse=True))
    for folder in candidates:
        if (folder/("pg_ctl.exe" if os.name=="nt" else "pg_ctl")).is_file():
            return folder.resolve()
    raise RuntimeError("Не найден PostgreSQL. Распакуйте рядом с EXE папку PostgreSQL или задайте PIXELART_DSN.")


def pgtool(folder, name, *args, cwd=None):
    file=folder/(name+(".exe" if os.name=="nt" else ""))
    env=dict(os.environ,LC_MESSAGES="C",PGCONNECT_TIMEOUT="5")
    result=subprocess.run([str(file),*map(str,args)],stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,stderr=subprocess.STDOUT,env=env,cwd=cwd,
        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),timeout=130)
    msg=result.stdout.decode("utf-8","replace").strip()
    if result.returncode:
        raise RuntimeError(f"Ошибка запуска {name}.\n{msg[-750:]}")
    return msg


@contextmanager
def connection_info(home=None):
    """Внешний сервер приложение не запускает и не останавливает."""
    external=os.getenv("PIXELART_DSN")
    if external and home is None:
        yield external
        return
    folder=binary_dir()
    home=Path(home or Path(os.getenv("LOCALAPPDATA") or Path.home())/"PixelArtGenerator"/"postgres").resolve()
    home.mkdir(mode=0o700,parents=True,exist_ok=True)
    data=home/"data"
    log=home/"server.log"
    keyfile=home/"local.key"
    if not (data/"PG_VERSION").exists():
        if data.exists():
            raise RuntimeError(f"Проверьте незавершённую инициализацию PostgreSQL в {data}.")
        if not keyfile.exists():
            with keyfile.open("x",encoding="ascii") as f:
                os.chmod(keyfile,0o600)
                f.write(secrets.token_urlsafe(32)+"\n"+secrets.token_urlsafe(32)+"\n")
        with tempfile.TemporaryDirectory(dir=home) as tmp:
            tmp=Path(tmp)
            init_options=[]
            # initdb для Windows вставляет путь share в SQL в системной кодировке.
            # На время первого запуска даём ему копии входных файлов по пути ASCII.
            if os.name=="nt" and not str(folder).isascii():
                if not str(tmp).isascii():
                    raise RuntimeError("Распакуйте комплект в папку с путём из латинских букв, например D:/PixelArt.")
                inputs=tmp/"pgshare"
                inputs.mkdir()
                for source in (folder.parent/"share").iterdir():
                    if source.is_file():
                        shutil.copyfile(source,inputs/source.name)
                init_options=["-L",str(inputs)]
            pgtool(folder,"initdb",*init_options,"-D",tmp.name+"/data","--encoding=UTF8","--locale=C",
                   "--auth=scram-sha-256","-U","pixel_admin","--pwfile=local.key",cwd=home)
            (tmp/"data").rename(data)
    if not keyfile.is_file():
        raise RuntimeError("Отсутствует local.key. Восстановите файл доступа локального сервера из резервной копии.")
    admin,password=keyfile.read_text(encoding="ascii").splitlines()
    if (data/"postmaster.pid").exists():
        raise RuntimeError("Редактор уже запущен или его сервер не завершился. Проверьте раздел README о повторном запуске.")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    executable=folder/("postgres.exe" if os.name=="nt" else "postgres")
    with log.open("ab") as logstream:
        process=subprocess.Popen([str(executable),"-D","data","-h","127.0.0.1","-p",str(port),
                "-c","max_connections=20","-c","shared_buffers=24MB","-c","log_min_error_statement=panic"],cwd=home,
                stdin=subprocess.DEVNULL,stdout=logstream,stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    try:
        conn={"host":"127.0.0.1","port":str(port),"connect_timeout":"3","sslmode":"disable"}
        for trial in range(150):
            if process.poll() is not None:
                error=log.read_bytes()[-540:].decode("utf8","replace")
                raise RuntimeError(f"PostgreSQL не запустился. Подробности в {log}.\n{error}")
            try:
                admin_db=psycopg.connect(**conn,user="pixel_admin",password=admin,dbname="postgres",autocommit=True)
                break
            except psycopg.OperationalError:
                time.sleep(.2)
        else:
            raise RuntimeError(f"Сервер не ответил. Журнал запуска — {log}.")
        with admin_db as db:
            if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='pixel_user'").fetchone():
                db.execute(sql.SQL("CREATE ROLE pixel_user LOGIN PASSWORD {}").format(sql.Literal(password)))
            if not db.execute("SELECT 1 FROM pg_database WHERE datname='pixelart'").fetchone():
                db.execute("CREATE DATABASE pixelart OWNER pixel_user")
        yield make_conninfo(**conn,dbname="pixelart",user="pixel_user",password=password)
    finally:
        if process.poll() is None:
            pgtool(folder,"pg_ctl","-D","data","-m","fast","-w","stop",cwd=home)
            process.wait(timeout=12)
