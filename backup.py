"""Make a weekly backup while the local application is running."""
import os, sqlite3, time, threading
from pathlib import Path
from contextlib import closing
def weekly(db):
    path=Path(db).resolve().parent/'backups'
    path.mkdir(exist_ok=True)
    copies=sorted(path.glob('weekly_*.db'),key=lambda p:p.stat().st_mtime,reverse=True)
    if copies and time.time()-copies[0].stat().st_mtime<7*86400:return
    dest=path/('weekly_'+time.strftime('%Y-%m-%d')+'.db')
    temp=dest.with_suffix('.tmp')
    try:
        with closing(sqlite3.connect(db)) as src, closing(sqlite3.connect(temp)) as dst:
            src.backup(dst)
        os.replace(temp,dest)
        try:os.chmod(dest,0o600)
        except OSError:pass
        for p in copies[7:]:p.unlink()
    finally:
        if temp.exists():temp.unlink()
def start(db):
    def run():
        while True:
            try:weekly(db)
            except Exception as e:print('Backup warning:',e)
            time.sleep(3600)
    threading.Thread(target=run,daemon=True).start()
