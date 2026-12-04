import os
import sqlite3
import hmac
import base64
from datetime import datetime
from flask import Flask, jsonify, request, send_from_directory

BASE = os.path.dirname(__file__)
DB = os.environ.get('DATABASE_PATH', os.path.join(BASE, 'data', 'submissions.db'))
app = Flask(__name__, static_folder='static')

AUTH_USER = os.environ.get('AUTH_USER', 'tracker')
AUTH_PASSWORD = os.environ.get('AUTH_PASSWORD', 'manuskript')
AUTH_ENABLED = os.environ.get('AUTH_ENABLED', 'true').lower() not in ('0', 'false', 'no')

@app.before_request
def require_auth():
    if not AUTH_ENABLED or request.path == '/health':
        return None
    header = request.headers.get('Authorization', '')
    if header.startswith('Basic '):
        try:
            decoded = base64.b64decode(header[6:]).decode('utf-8')
            user, password = decoded.split(':', 1)
            if hmac.compare_digest(user, AUTH_USER) and hmac.compare_digest(password, AUTH_PASSWORD):
                return None
        except (ValueError, UnicodeDecodeError):
            pass
    return ('Authentifizierung erforderlich', 401, {'WWW-Authenticate': 'Basic realm="Manuskript-Tracker"'})

def now(): return datetime.now().strftime('%Y-%m-%d %H:%M:%S')
def db():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys = ON')
    return con

def init_db():
    con = db()
    con.executescript('''
    CREATE TABLE IF NOT EXISTS books (
      id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, pen_name TEXT NOT NULL,
      notes TEXT DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS submissions (
      id INTEGER PRIMARY KEY AUTOINCREMENT, book_id INTEGER, title TEXT NOT NULL, pen_name TEXT NOT NULL,
      recipient TEXT NOT NULL, recipient_type TEXT NOT NULL CHECK(recipient_type IN ('Verlag','Agentur')),
      status TEXT NOT NULL DEFAULT 'Entwurf', sent_date TEXT, response_date TEXT,
      notes TEXT DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS history (
      id INTEGER PRIMARY KEY AUTOINCREMENT, submission_id INTEGER NOT NULL,
      action TEXT NOT NULL, details TEXT DEFAULT '', changed_at TEXT NOT NULL,
      FOREIGN KEY(submission_id) REFERENCES submissions(id) ON DELETE CASCADE
    );
    ''')
    columns = {row['name'] for row in con.execute('PRAGMA table_info(submissions)')}
    if 'book_id' not in columns:
        con.execute('ALTER TABLE submissions ADD COLUMN book_id INTEGER REFERENCES books(id)')
    # Migrate entries from the original flat model into books.
    for row in con.execute('SELECT DISTINCT title, pen_name FROM submissions WHERE book_id IS NULL').fetchall():
        stamp = now()
        book = con.execute('SELECT id FROM books WHERE title=? AND pen_name=?', (row['title'], row['pen_name'])).fetchone()
        book_id = book['id'] if book else con.execute('INSERT INTO books (title,pen_name,created_at,updated_at) VALUES (?,?,?,?)', (row['title'],row['pen_name'],stamp,stamp)).lastrowid
        con.execute('UPDATE submissions SET book_id=? WHERE title=? AND pen_name=? AND book_id IS NULL', (book_id,row['title'],row['pen_name']))
    con.commit(); con.close()

@app.get('/')
def index(): return send_from_directory('static', 'index.html')

@app.get('/api/submissions')
def list_submissions():
    con = db(); rows = con.execute('SELECT s.*, b.title AS book_title, b.pen_name AS book_pen_name FROM submissions s LEFT JOIN books b ON b.id=s.book_id ORDER BY COALESCE(s.sent_date, s.created_at) DESC, s.id DESC').fetchall(); con.close()
    return jsonify([dict(r) for r in rows])

@app.get('/api/books')
def list_books():
    con = db(); rows = con.execute('SELECT b.*, COUNT(s.id) AS submission_count FROM books b LEFT JOIN submissions s ON s.book_id=b.id GROUP BY b.id ORDER BY b.title COLLATE NOCASE').fetchall(); con.close()
    return jsonify([dict(r) for r in rows])

@app.post('/api/books')
def create_book():
    data = request.json or {}
    if not str(data.get('title','')).strip() or not str(data.get('pen_name','')).strip(): return jsonify(error='Titel und Autorenname sind Pflichtfelder'), 400
    stamp=now(); con=db(); cur=con.execute('INSERT INTO books (title,pen_name,notes,created_at,updated_at) VALUES (?,?,?,?,?)',(data['title'].strip(),data['pen_name'].strip(),data.get('notes','').strip(),stamp,stamp)); con.commit(); con.close(); return jsonify(id=cur.lastrowid), 201

@app.post('/api/submissions')
def create_submission():
    data = request.json or {}; required = ['book_id','recipient','recipient_type']
    if any(not str(data.get(k, '')).strip() for k in required): return jsonify(error='Buch, Empfänger und Art sind Pflichtfelder'), 400
    stamp = now(); status = data.get('status') or 'Entwurf'
    con = db(); book=con.execute('SELECT title,pen_name FROM books WHERE id=?',(data['book_id'],)).fetchone()
    if not book: con.close(); return jsonify(error='Buch nicht gefunden'), 400
    cur = con.execute('INSERT INTO submissions (book_id,title,pen_name,recipient,recipient_type,status,sent_date,response_date,notes,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
      (data['book_id'],book['title'],book['pen_name'],data['recipient'].strip(),data['recipient_type'],status,data.get('sent_date') or None,data.get('response_date') or None,data.get('notes','').strip(),stamp,stamp))
    sid = cur.lastrowid; con.execute('INSERT INTO history (submission_id,action,details,changed_at) VALUES (?,?,?,?)',(sid,'Einreichung angelegt',f"Status: {status}",stamp)); con.commit(); con.close()
    return jsonify(id=sid), 201

@app.route('/api/submissions/<int:sid>', methods=['PUT','DELETE'])
def submission(sid):
    con = db(); old = con.execute('SELECT * FROM submissions WHERE id=?',(sid,)).fetchone()
    if not old: con.close(); return jsonify(error='Nicht gefunden'), 404
    if request.method == 'DELETE':
        con.execute('DELETE FROM submissions WHERE id=?',(sid,)); con.commit(); con.close(); return '', 204
    data = request.json or {}; fields = ['book_id','recipient','recipient_type','status','sent_date','response_date','notes']
    values = [data.get(f, old[f]) or None for f in fields]; values[6] = values[6] or ''
    book=con.execute('SELECT title,pen_name FROM books WHERE id=?',(values[0],)).fetchone()
    if not book: con.close(); return jsonify(error='Buch nicht gefunden'), 400
    values = [values[0], values[1], values[2], values[3], values[4], values[5], values[6]]
    stamp = now(); con.execute('UPDATE submissions SET book_id=?,title=?,pen_name=?,recipient=?,recipient_type=?,status=?,sent_date=?,response_date=?,notes=?,updated_at=? WHERE id=?',(values[0],book['title'],book['pen_name'],*values[1:],stamp,sid))
    changes=[]
    for f, val in zip(fields, values):
        if str(val or '') != str(old[f] or ''): changes.append(f'{f}: {old[f] or "—"} → {val or "—"}')
    if changes: con.execute('INSERT INTO history (submission_id,action,details,changed_at) VALUES (?,?,?,?)',(sid,'Einreichung geändert','; '.join(changes),stamp))
    con.commit(); con.close(); return jsonify(ok=True)

@app.get('/api/submissions/<int:sid>/history')
def submission_history(sid):
    con = db(); rows=con.execute('SELECT * FROM history WHERE submission_id=? ORDER BY changed_at DESC,id DESC',(sid,)).fetchall(); con.close(); return jsonify([dict(r) for r in rows])

@app.get('/health')
def health(): return {'status':'ok'}

init_db()
if __name__ == '__main__': app.run(host='0.0.0.0', port=int(os.environ.get('PORT',5000)))
