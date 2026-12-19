"""Reserve a non-reused logical session in a local trusted SQLite database."""
import argparse
from pathlib import Path
import sqlite3

def allocate(path):
    db=sqlite3.connect(path,isolation_level=None)
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS doorline_epoch (singleton INTEGER PRIMARY KEY CHECK(singleton=1), counter INTEGER NOT NULL CHECK(typeof(counter)='integer' AND counter>0))")
        row=db.execute("SELECT counter FROM doorline_epoch WHERE singleton=1").fetchone()
        if row is None:
            value=1
            db.execute("INSERT INTO doorline_epoch VALUES(1,?)",(value,))
        else:
            value=row[0]+1
            db.execute("UPDATE doorline_epoch SET counter=? WHERE singleton=1",(value,))
        db.commit()
        return value
    finally:
        db.close()

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--store",required=True,type=Path)
    print(allocate(p.parse_args().store))
