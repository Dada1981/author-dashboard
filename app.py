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
    CREATE TABLE IF NOT EXISTS submissions (
      id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, pen_name TEXT NOT NULL,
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
    con.commit(); con.close()

@app.get('/')
def index(): return send_from_directory('static', 'index.html')

@app.get('/api/submissions')
def list_submissions():
    con = db(); rows = con.execute('SELECT * FROM submissions ORDER BY COALESCE(sent_date, created_at) DESC, id DESC').fetchall(); con.close()
    return jsonify([dict(r) for r in rows])

@app.post('/api/submissions')
def create_submission():
    data = request.json or {}; required = ['title','pen_name','recipient','recipient_type']
    if any(not str(data.get(k, '')).strip() for k in required): return jsonify(error='Pflichtfelder fehlen'), 400
    stamp = now(); status = data.get('status') or 'Entwurf'
    con = db(); cur = con.execute('INSERT INTO submissions (title,pen_name,recipient,recipient_type,status,sent_date,response_date,notes,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)',
      (data['title'].strip(),data['pen_name'].strip(),data['recipient'].strip(),data['recipient_type'],status,data.get('sent_date') or None,data.get('response_date') or None,data.get('notes','').strip(),stamp,stamp))
    sid = cur.lastrowid; con.execute('INSERT INTO history (submission_id,action,details,changed_at) VALUES (?,?,?,?)',(sid,'Einreichung angelegt',f"Status: {status}",stamp)); con.commit(); con.close()
    return jsonify(id=sid), 201

@app.route('/api/submissions/<int:sid>', methods=['PUT','DELETE'])
def submission(sid):
    con = db(); old = con.execute('SELECT * FROM submissions WHERE id=?',(sid,)).fetchone()
    if not old: con.close(); return jsonify(error='Nicht gefunden'), 404
    if request.method == 'DELETE':
        con.execute('DELETE FROM submissions WHERE id=?',(sid,)); con.commit(); con.close(); return '', 204
    data = request.json or {}; fields = ['title','pen_name','recipient','recipient_type','status','sent_date','response_date','notes']
    values = [data.get(f, old[f]) or None for f in fields]; values[7] = values[7] or ''
    stamp = now(); con.execute('UPDATE submissions SET title=?,pen_name=?,recipient=?,recipient_type=?,status=?,sent_date=?,response_date=?,notes=?,updated_at=? WHERE id=?',(*values,stamp,sid))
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
