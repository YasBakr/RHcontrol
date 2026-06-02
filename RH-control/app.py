"""
SmartPonto — app.py
Flask 127.0.0.1:8080 | MySQL via flask-mysqldb | JWT separado RH/Func
Regras: tolerância 10min, estagiário sem hora extra, DSR, falta justificada conta horas
"""

import os, io, json, calendar
from datetime import datetime, timedelta, date
from functools import wraps

import bcrypt
from flask import Flask, jsonify, request, send_file, render_template
from flask_mysqldb import MySQL
from flask_jwt_extended import (JWTManager, create_access_token,
                                 jwt_required, get_jwt_identity, get_jwt)
from flask_cors import CORS
from flask_mail import Mail, Message
from apscheduler.schedulers.background import BackgroundScheduler

from utils.gerar_holerite import calcular_holerite, gerar_pdf_holerite, salvar_holerite
from utils.gerar_planilha import gerar_xlsx_ponto, gerar_xlsx_todos

# ── App ────────────────────────────────────────────────────
app = Flask(__name__, static_folder='static', template_folder='templates')
app.config.update(
    SECRET_KEY               = os.environ.get('SECRET_KEY', 'smartponto-secret-2025'),
    JWT_SECRET_KEY           = os.environ.get('JWT_SECRET', 'smartponto-jwt-2025'),
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=10),
    MYSQL_HOST               = os.environ.get('DB_HOST', '127.0.0.1'),
    MYSQL_PORT               = int(os.environ.get('DB_PORT', 3306)),
    MYSQL_USER               = os.environ.get('DB_USER', 'root'),
    MYSQL_PASSWORD           = os.environ.get('DB_PASS', '0000'),
    MYSQL_DB                 = os.environ.get('DB_NAME', 'smartponto'),
    MYSQL_CURSORCLASS        = 'DictCursor',
    MAIL_SERVER              = os.environ.get('MAIL_SMTP', 'smtp.gmail.com'),
    MAIL_PORT                = int(os.environ.get('MAIL_PORT', 587)),
    MAIL_USE_TLS             = True,
    MAIL_USERNAME            = os.environ.get('MAIL_USER', ''),
    MAIL_PASSWORD            = os.environ.get('MAIL_PASS', ''),
    UPLOAD_FOTOS             = 'static/fotos',
    UPLOAD_ANEXOS            = 'static/anexos',
    HOLERITES_DIR            = 'static/holerites',
    PLANILHAS_DIR            = 'static/planilhas',
    MAX_CONTENT_LENGTH       = 10 * 1024 * 1024,
)
for d in ('static/fotos','static/anexos','static/holerites','static/planilhas'):
    os.makedirs(d, exist_ok=True)

mysql = MySQL(app)
jwt   = JWTManager(app)
mail  = Mail(app)
CORS(app, resources={r'/api/*': {'origins': '*'}})

# ══════════════════════════════════════════════════════════
# Helpers
# ══════════════════════════════════════════════════════════
def db():
    return mysql.connection.cursor()

def commit():
    mysql.connection.commit()

def err(msg, code=400):
    return jsonify(msg=msg), code

def ok(**kw):
    return jsonify(kw)

def ok_data(data):
    return jsonify(data)

def ser(row):
    """Serializa datas/timedelta de um dict."""
    if not row:
        return row
    return {k: str(v) if isinstance(v, (date, datetime, timedelta)) else v
            for k, v in row.items()}

def ser_list(rows):
    return [ser(r) for r in rows]

def hash_senha(s):
    return bcrypt.hashpw(s.encode(), bcrypt.gensalt()).decode()

def chk_senha(s, h):
    return bcrypt.checkpw(s.encode(), h.encode())

def get_config(chave, default=''):
    cur = db()
    cur.execute('SELECT valor FROM configuracoes WHERE chave=%s', (chave,))
    row = cur.fetchone()
    return row['valor'] if row else default

def empresa_info():
    return {
        'nome':     get_config('empresa_nome', 'Empresa'),
        'cnpj':     get_config('empresa_cnpj', ''),
        'endereco': get_config('empresa_endereco', ''),
    }

# ── Auth decorators ────────────────────────────────────────
def rh_required(fn):
    @wraps(fn)
    @jwt_required()
    def wrapper(*a, **kw):
        if get_jwt().get('tipo') != 'rh':
            return err('Acesso restrito ao RH', 403)
        return fn(*a, **kw)
    return wrapper

def func_required(fn):
    @wraps(fn)
    @jwt_required()
    def wrapper(*a, **kw):
        if get_jwt().get('tipo') != 'funcionario':
            return err('Acesso restrito a funcionários', 403)
        return fn(*a, **kw)
    return wrapper

# ── Registros por data ─────────────────────────────────────
def registros_por_data(cur, fid, mes=None, ano=None):
    if mes and ano:
        cur.execute('''
            SELECT data, tipo, hora, origem, obs
            FROM registros_ponto
            WHERE funcionario_id=%s AND MONTH(data)=%s AND YEAR(data)=%s
            ORDER BY data, hora
        ''', (fid, mes, ano))
    else:
        cur.execute('''
            SELECT data, tipo, hora, origem, obs
            FROM registros_ponto WHERE funcionario_id=%s ORDER BY data, hora
        ''', (fid,))
    result = []
    for r in cur.fetchall():
        result.append({'data': str(r['data']), 'tipo': r['tipo'],
                       'hora': str(r['hora']), 'origem': r['origem'], 'obs': r['obs']})
    return result

# ── Próximo tipo de ponto ──────────────────────────────────
_LABELS   = {'entrada':'Entrada','saida_almoco':'Saída para Almoço',
             'retorno_almoco':'Retorno do Almoço','saida':'Saída'}
_SEQUENCIA = ['entrada','saida_almoco','retorno_almoco','saida']

def proximo_tipo(fid, cur):
    cur.execute('''
        SELECT tipo FROM registros_ponto
        WHERE funcionario_id=%s AND data=%s ORDER BY hora
    ''', (fid, date.today().isoformat()))
    feitos = [r['tipo'] for r in cur.fetchall()]
    for t in _SEQUENCIA:
        if t not in feitos:
            return t
    return 'entrada'

# ══════════════════════════════════════════════════════════
# Páginas HTML
# ══════════════════════════════════════════════════════════
@app.route('/')
@app.route('/login-funcionario')
def pg_login_func():   return render_template('login_funcionario.html')

@app.route('/login-rh')
def pg_login_rh():     return render_template('login_rh.html')

@app.route('/dashboard-rh')
def pg_dashboard():    return render_template('dashboard_rh.html')

@app.route('/portal-funcionario')
def pg_portal():       return render_template('portal_funcionario.html')

# ══════════════════════════════════════════════════════════
# AUTH
# ══════════════════════════════════════════════════════════
@app.route('/api/auth/login/rh', methods=['POST'])
def auth_login_rh():
    d = request.json or {}
    email = d.get('email','').strip()
    senha = d.get('senha','')
    if not email or not senha:
        return err('Preencha e-mail e senha')
    cur = db()
    cur.execute('SELECT * FROM usuarios_rh WHERE email=%s AND ativo=1', (email,))
    user = cur.fetchone()
    if not user or not chk_senha(senha, user['senha_hash']):
        return err('Credenciais inválidas', 401)
    token = create_access_token(str(user['id']),
                                additional_claims={'tipo':'rh','nivel':user['nivel']})
    return ok(access_token=token, nome=user['nome'], nivel=user['nivel'])

@app.route('/api/auth/login/funcionario', methods=['POST'])
def auth_login_func():
    d   = request.json or {}
    cpf = d.get('cpf','').replace('.','').replace('-','').strip()
    senha = d.get('senha','')
    if not cpf or not senha:
        return err('Preencha CPF e senha')
    cur = db()
    cur.execute('''
        SELECT * FROM funcionarios
        WHERE REPLACE(REPLACE(cpf,".",""),"-","")=%s AND ativo=1
    ''', (cpf,))
    func = cur.fetchone()
    if not func:
        return err('CPF não encontrado', 401)
    cur.execute('SELECT senha_hash FROM func_senhas WHERE funcionario_id=%s', (func['id'],))
    row_s = cur.fetchone()
    if row_s:
        if not chk_senha(senha, row_s['senha_hash']):
            return err('Senha incorreta', 401)
    else:
        if senha != ''.join(filter(str.isdigit, func['cpf'])):
            return err('Senha incorreta', 401)
    token = create_access_token(str(func['id']),
                                additional_claims={'tipo':'funcionario'})
    return ok(access_token=token, id=func['id'], nome=func['nome'])

# ══════════════════════════════════════════════════════════
# DEPARTAMENTOS & TURNOS
# ══════════════════════════════════════════════════════════
@app.route('/api/rh/departamentos')
@rh_required
def api_departamentos():
    cur = db()
    cur.execute('SELECT * FROM departamentos WHERE ativo=1 ORDER BY nome')
    return ok(departamentos=cur.fetchall())

@app.route('/api/rh/turnos')
@jwt_required()
def api_turnos():
    cur = db()
    cur.execute('SELECT * FROM turnos WHERE ativo=1 ORDER BY nome')
    return ok(turnos=ser_list(cur.fetchall()))

# ══════════════════════════════════════════════════════════
# BENEFÍCIOS
# ══════════════════════════════════════════════════════════
@app.route('/api/rh/beneficios', methods=['GET'])
@rh_required
def api_ben_list():
    cur = db()
    cur.execute('SELECT * FROM beneficios ORDER BY nome')
    return ok(beneficios=cur.fetchall())

@app.route('/api/rh/beneficios', methods=['POST'])
@rh_required
def api_ben_create():
    d = request.json or {}
    cur = db()
    cur.execute('INSERT INTO beneficios (nome,descricao,valor) VALUES (%s,%s,%s)',
                (d['nome'], d.get('descricao',''), float(d.get('valor',0))))
    commit()
    return ok(id=cur.lastrowid)

@app.route('/api/rh/beneficios/<int:bid>', methods=['PUT'])
@rh_required
def api_ben_update(bid):
    d = request.json or {}
    cur = db()
    cur.execute('UPDATE beneficios SET nome=%s,descricao=%s,valor=%s WHERE id=%s',
                (d['nome'], d.get('descricao',''), float(d.get('valor',0)), bid))
    commit()
    return ok()

# ══════════════════════════════════════════════════════════
# FUNCIONÁRIOS
# ══════════════════════════════════════════════════════════
@app.route('/api/rh/funcionarios', methods=['GET'])
@rh_required
def api_func_list():
    cur = db()
    cur.execute('''
        SELECT f.*, d.nome AS departamento_nome, t.nome AS turno_nome
        FROM funcionarios f
        LEFT JOIN departamentos d ON d.id=f.departamento_id
        LEFT JOIN turnos t ON t.id=f.turno_id
        ORDER BY f.nome
    ''')
    return ok(funcionarios=ser_list(cur.fetchall()))

@app.route('/api/rh/funcionarios/<int:fid>', methods=['GET'])
@rh_required
def api_func_get(fid):
    cur = db()
    cur.execute('''
        SELECT f.*, d.nome AS departamento_nome,
               t.entrada, t.saida, t.saida_almoco, t.retorno_almoco,
               t.adicional_not, t.nome AS turno_nome
        FROM funcionarios f
        LEFT JOIN departamentos d ON d.id=f.departamento_id
        LEFT JOIN turnos t ON t.id=f.turno_id
        WHERE f.id=%s
    ''', (fid,))
    func = cur.fetchone()
    if not func:
        return err('Funcionário não encontrado', 404)
    cur.execute('SELECT beneficio_id FROM funcionario_beneficios WHERE funcionario_id=%s AND ativo=1', (fid,))
    bens = [r['beneficio_id'] for r in cur.fetchall()]
    cur.execute('SELECT * FROM contatos_familiares WHERE funcionario_id=%s', (fid,))
    fams = cur.fetchall()
    return ok(funcionario=ser(func), beneficios=bens, familiares=fams)

def _salvar_funcionario(fid=None):
    f     = request.form
    files = request.files
    cur   = db()

    SALARIO_MIN = 7.37 * 220.0  # R$ 1.621,40

    campos = {
        'nome':           f.get('nome','').strip(),
        'cpf':            f.get('cpf','').strip(),
        'rg':             f.get('rg',''),
        'data_nasc':      f.get('data_nasc') or None,
        'sexo':           f.get('sexo') or None,
        'email':          f.get('email',''),
        'telefone':       f.get('telefone',''),
        'endereco':       f.get('endereco',''),
        'cargo':          f.get('cargo',''),
        'tipo_contrato':  f.get('tipo_contrato','clt'),
        'departamento_id':f.get('departamento_id') or None,
        'turno_id':       f.get('turno_id') or None,
        'salario_base':   float(f.get('salario_base',0) or 0),
        'data_admissao':  f.get('data_admissao') or None,
        'data_demissao':  f.get('data_demissao') or None,
        'ativo':          int(f.get('ativo',1)),
    }

    # Validações
    obrig = [('nome','Nome'),('cpf','CPF'),('cargo','Cargo'),
             ('departamento_id','Departamento'),('turno_id','Turno'),
             ('data_admissao','Data de Admissão')]
    for campo, label in obrig:
        if not campos.get(campo):
            return None, f'{label} é obrigatório'

    if campos['salario_base'] < SALARIO_MIN:
        return None, (f'Salário R$ {campos["salario_base"]:.2f} abaixo do mínimo legal '
                      f'(R$ {SALARIO_MIN:.2f} = R$ 7,37/h × 220h)')

    if fid:
        sets = ', '.join(f'{k}=%s' for k in campos)
        cur.execute(f'UPDATE funcionarios SET {sets} WHERE id=%s',
                    (*campos.values(), fid))
        func_id = fid
    else:
        cols = ', '.join(campos.keys())
        phs  = ', '.join(['%s'] * len(campos))
        cur.execute(f'INSERT INTO funcionarios ({cols}) VALUES ({phs})',
                    tuple(campos.values()))
        func_id = cur.lastrowid

    # Senha
    senha = f.get('senha','').strip()
    if senha:
        h = hash_senha(senha)
        cur.execute('''
            INSERT INTO func_senhas (funcionario_id, senha_hash) VALUES (%s,%s)
            ON DUPLICATE KEY UPDATE senha_hash=%s
        ''', (func_id, h, h))

    # Benefícios
    try:
        bens_ids = json.loads(f.get('beneficios_ids','[]'))
    except Exception:
        bens_ids = []
    if fid:
        cur.execute('DELETE FROM funcionario_beneficios WHERE funcionario_id=%s', (func_id,))
    for bid in bens_ids:
        cur.execute('INSERT IGNORE INTO funcionario_beneficios (funcionario_id,beneficio_id) VALUES (%s,%s)',
                    (func_id, bid))

    # Familiares
    try:
        fams = json.loads(f.get('familiares','[]'))
    except Exception:
        fams = []
    if fid:
        cur.execute('DELETE FROM contatos_familiares WHERE funcionario_id=%s', (func_id,))
    for fam in fams:
        if fam.get('nome'):
            cur.execute('''
                INSERT INTO contatos_familiares (funcionario_id,nome,parentesco,telefone)
                VALUES (%s,%s,%s,%s)
            ''', (func_id, fam['nome'], fam.get('parentesco',''), fam.get('telefone','')))

    # Fotos
    os.makedirs(app.config['UPLOAD_FOTOS'], exist_ok=True)
    primeira = None
    for i, foto in enumerate(files.getlist('fotos')[:4]):
        if foto and foto.filename:
            ext  = os.path.splitext(foto.filename)[1].lower() or '.jpg'
            path = os.path.join(app.config['UPLOAD_FOTOS'], f'{func_id}_{i+1}{ext}')
            foto.save(path)
            if i == 0:
                primeira = path
            cur.execute('''
                INSERT INTO face_encodings (funcionario_id,foto_path) VALUES (%s,%s)
                ON DUPLICATE KEY UPDATE foto_path=%s
            ''', (func_id, path, path))
    if primeira:
        cur.execute('UPDATE funcionarios SET foto_path=%s WHERE id=%s', (primeira, func_id))

    commit()
    return func_id, None

@app.route('/api/rh/funcionarios', methods=['POST'])
@rh_required
def api_func_create():
    fid, erro = _salvar_funcionario()
    if erro: return err(erro)
    return ok(id=fid)

@app.route('/api/rh/funcionarios/<int:fid>', methods=['PUT'])
@rh_required
def api_func_update(fid):
    _, erro = _salvar_funcionario(fid)
    if erro: return err(erro)
    return ok()

# ══════════════════════════════════════════════════════════
# PRESENÇAS HOJE
# ══════════════════════════════════════════════════════════
@app.route('/api/rh/presencas-hoje')
@rh_required
def api_presencas_hoje():
    hoje = date.today().isoformat()
    cur  = db()
    cur.execute('SELECT COUNT(*) AS tot FROM funcionarios WHERE ativo=1')
    total = cur.fetchone()['tot']
    cur.execute('''
        SELECT f.id, f.nome,
            MAX(CASE WHEN r.tipo='entrada'        THEN TIME_FORMAT(r.hora,'%%H:%%i') END) AS entrada,
            MAX(CASE WHEN r.tipo='saida_almoco'   THEN TIME_FORMAT(r.hora,'%%H:%%i') END) AS saida_almoco,
            MAX(CASE WHEN r.tipo='retorno_almoco' THEN TIME_FORMAT(r.hora,'%%H:%%i') END) AS retorno_almoco,
            MAX(CASE WHEN r.tipo='saida'          THEN TIME_FORMAT(r.hora,'%%H:%%i') END) AS saida
        FROM funcionarios f
        LEFT JOIN registros_ponto r ON r.funcionario_id=f.id AND r.data=%s
        WHERE f.ativo=1
        GROUP BY f.id, f.nome ORDER BY f.nome
    ''', (hoje,))
    lista = cur.fetchall()
    for row in lista:
        row['status'] = 'presente' if row['entrada'] else 'ausente'
    presentes = sum(1 for r in lista if r['status'] == 'presente')
    return ok(total=total, presentes=presentes, ausentes=total-presentes, lista=lista)

# ══════════════════════════════════════════════════════════
# REGISTROS DE PONTO — RH
# ══════════════════════════════════════════════════════════
@app.route('/api/rh/registros')
@rh_required
def api_registros():
    data_f = request.args.get('data')
    fid    = request.args.get('funcionario_id')
    tipo   = request.args.get('tipo')
    cur    = db()
    q = '''
        SELECT r.*, f.nome,
               TIME_FORMAT(r.hora,'%%H:%%i') AS hora,
               DATE_FORMAT(r.data,'%%Y-%%m-%%d') AS data
        FROM registros_ponto r
        JOIN funcionarios f ON f.id=r.funcionario_id WHERE 1=1
    '''
    params = []
    if data_f: q += ' AND r.data=%s';           params.append(data_f)
    if fid:    q += ' AND r.funcionario_id=%s'; params.append(fid)
    if tipo:   q += ' AND r.tipo=%s';           params.append(tipo)
    q += ' ORDER BY r.data DESC, r.hora DESC LIMIT 500'
    cur.execute(q, params)
    return ok(registros=cur.fetchall())

# ══════════════════════════════════════════════════════════
# PLANILHA XLSX
# ══════════════════════════════════════════════════════════
@app.route('/api/relatorios/planilha')
@rh_required
def api_planilha():
    mes = int(request.args.get('mes', date.today().month))
    ano = int(request.args.get('ano', date.today().year))
    fid = request.args.get('funcionario_id')
    cur = db()
    emp = empresa_info()

    def _turno_dict(func):
        return {'entrada': func.get('entrada'), 'saida': func.get('saida'),
                'saida_almoco': func.get('saida_almoco'),
                'retorno_almoco': func.get('retorno_almoco'),
                'adicional_not': func.get('adicional_not')}

    if fid:
        cur.execute('''
            SELECT f.*, t.entrada, t.saida, t.saida_almoco, t.retorno_almoco, t.adicional_not
            FROM funcionarios f LEFT JOIN turnos t ON t.id=f.turno_id WHERE f.id=%s
        ''', (fid,))
        func = cur.fetchone()
        if not func: return err('Funcionário não encontrado', 404)
        func = ser(func)
        func['turno'] = _turno_dict(func)
        regs = registros_por_data(cur, fid, mes, ano)
        xlsx = gerar_xlsx_ponto(regs, func, emp, mes, ano)
        fname = f'ponto_{func["nome"].replace(" ","_")}_{mes:02d}_{ano}.xlsx'
    else:
        cur.execute('''
            SELECT f.*, t.entrada, t.saida, t.saida_almoco, t.retorno_almoco, t.adicional_not
            FROM funcionarios f LEFT JOIN turnos t ON t.id=f.turno_id WHERE f.ativo=1 ORDER BY f.nome
        ''')
        funcs = cur.fetchall()
        lista = []
        for func in funcs:
            func = ser(func)
            func['turno'] = _turno_dict(func)
            lista.append({'funcionario': func, 'registros': registros_por_data(cur, func['id'], mes, ano)})
        xlsx  = gerar_xlsx_todos(lista, emp, mes, ano)
        fname = f'ponto_todos_{mes:02d}_{ano}.xlsx'

    return send_file(io.BytesIO(xlsx),
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True, download_name=fname)

# ══════════════════════════════════════════════════════════
# HOLERITES
# ══════════════════════════════════════════════════════════
@app.route('/api/rh/holerites')
@rh_required
def api_hol_list():
    cur = db()
    cur.execute('''
        SELECT h.*, f.nome FROM holerites h
        JOIN funcionarios f ON f.id=h.funcionario_id
        ORDER BY h.gerado_em DESC
    ''')
    return ok(holerites=ser_list(cur.fetchall()))

def _gerar_holerite(fid, mes, ano):
    cur = db()
    cur.execute('''
        SELECT f.*, t.entrada, t.saida, t.saida_almoco, t.retorno_almoco,
               t.adicional_not, t.nome AS turno_nome, d.nome AS departamento_nome
        FROM funcionarios f
        LEFT JOIN turnos t ON t.id=f.turno_id
        LEFT JOIN departamentos d ON d.id=f.departamento_id
        WHERE f.id=%s
    ''', (fid,))
    func = cur.fetchone()
    if not func:
        raise ValueError('Funcionário não encontrado')
    func = ser(func)

    turno = {
        'nome': func.get('turno_nome',''),
        'entrada': func.get('entrada'), 'saida': func.get('saida'),
        'saida_almoco': func.get('saida_almoco'),
        'retorno_almoco': func.get('retorno_almoco'),
        'adicional_not': func.get('adicional_not'),
    }

    cur.execute('''
        SELECT b.* FROM beneficios b
        JOIN funcionario_beneficios fb ON fb.beneficio_id=b.id
        WHERE fb.funcionario_id=%s AND fb.ativo=1
    ''', (fid,))
    bens = cur.fetchall()

    regs = registros_por_data(cur, fid, mes, ano)

    # Justificativas aceitas do mês
    cur.execute('''
        SELECT data_ref FROM justificativas
        WHERE funcionario_id=%s AND status='aprovada'
          AND MONTH(data_ref)=%s AND YEAR(data_ref)=%s
    ''', (fid, mes, ano))
    just_aceitas = {str(r['data_ref']) for r in cur.fetchall()}

    dados = calcular_holerite(func, regs, turno, bens, mes, ano,
                               justificativas_aceitas=just_aceitas)
    emp = empresa_info()
    pdf = gerar_pdf_holerite(dados, func, emp)
    path = salvar_holerite(pdf, fid, mes, ano, app.config['HOLERITES_DIR'])

    cur.execute('''
        INSERT INTO holerites (funcionario_id,mes,ano,salario_bruto,total_descontos,salario_liquido,pdf_path)
        VALUES (%s,%s,%s,%s,%s,%s,%s)
        ON DUPLICATE KEY UPDATE
          salario_bruto=%s, total_descontos=%s, salario_liquido=%s, pdf_path=%s, gerado_em=NOW()
    ''', (fid, mes, ano,
          dados['salario_bruto'], dados['total_descontos'], dados['salario_liquido'], path,
          dados['salario_bruto'], dados['total_descontos'], dados['salario_liquido'], path))
    commit()
    return pdf

@app.route('/api/holerites/<int:hid>/pdf')
@jwt_required()
def api_hol_pdf(hid):
    cur = db()
    claims = get_jwt()
    q = 'SELECT h.*, f.nome FROM holerites h JOIN funcionarios f ON f.id=h.funcionario_id WHERE h.id=%s'
    params = [hid]
    if claims.get('tipo') == 'funcionario':
        q += ' AND h.funcionario_id=%s'
        params.append(int(get_jwt_identity()))
    cur.execute(q, params)
    h = cur.fetchone()
    if not h: return err('Holerite não encontrado', 404)
    pdf = _gerar_holerite(h['funcionario_id'], h['mes'], h['ano'])
    return send_file(io.BytesIO(pdf), mimetype='application/pdf',
                     download_name=f"holerite_{h['mes']:02d}_{h['ano']}.pdf")

@app.route('/api/holerites/<int:fid>/<int:mes>/<int:ano>/pdf')
@rh_required
def api_hol_gerar(fid, mes, ano):
    pdf = _gerar_holerite(fid, mes, ano)
    return send_file(io.BytesIO(pdf), mimetype='application/pdf',
                     download_name=f'holerite_{fid}_{mes:02d}_{ano}.pdf')

# ══════════════════════════════════════════════════════════
# SOLICITAÇÕES — RH
# ══════════════════════════════════════════════════════════
@app.route('/api/rh/solicitacoes/pendentes')
@rh_required
def api_sol_pendentes():
    cur = db()
    cur.execute('''
        SELECT s.*, f.nome FROM solicitacoes s
        JOIN funcionarios f ON f.id=s.funcionario_id
        WHERE s.status='pendente' ORDER BY s.criado_em DESC
    ''')
    return ok(solicitacoes=ser_list(cur.fetchall()))

@app.route('/api/rh/solicitacoes/todas')
@rh_required
def api_sol_todas():
    cur = db()
    cur.execute('''
        SELECT s.*, f.nome FROM solicitacoes s
        JOIN funcionarios f ON f.id=s.funcionario_id
        ORDER BY s.criado_em DESC LIMIT 200
    ''')
    return ok(solicitacoes=ser_list(cur.fetchall()))

@app.route('/api/rh/solicitacoes/<int:sid>', methods=['PUT'])
@rh_required
def api_sol_update(sid):
    d = request.json or {}
    cur = db()
    cur.execute('UPDATE solicitacoes SET status=%s, obs_rh=%s WHERE id=%s',
                (d.get('status'), d.get('obs_rh',''), sid))
    commit()
    return ok()

# ══════════════════════════════════════════════════════════
# JUSTIFICATIVAS — RH
# ══════════════════════════════════════════════════════════
@app.route('/api/rh/justificativas')
@rh_required
def api_just_list():
    status = request.args.get('status')
    cur = db()
    q = '''
        SELECT j.*, f.nome FROM justificativas j
        JOIN funcionarios f ON f.id=j.funcionario_id WHERE 1=1
    '''
    params = []
    if status:
        q += ' AND j.status=%s'
        params.append(status)
    q += ' ORDER BY j.criado_em DESC'
    cur.execute(q, params)
    return ok(justificativas=ser_list(cur.fetchall()))

@app.route('/api/rh/justificativas/<int:jid>', methods=['PUT'])
@rh_required
def api_just_update(jid):
    d = request.json or {}
    cur = db()
    cur.execute('UPDATE justificativas SET status=%s, obs_rh=%s WHERE id=%s',
                (d.get('status'), d.get('obs_rh',''), jid))
    commit()
    return ok()

# ══════════════════════════════════════════════════════════
# NOTIFICAÇÕES — RH
# ══════════════════════════════════════════════════════════
@app.route('/api/rh/notificacoes', methods=['GET'])
@rh_required
def api_notif_rh_list():
    cur = db()
    cur.execute('''
        SELECT n.*, f.nome AS funcionario_nome FROM notificacoes n
        LEFT JOIN funcionarios f ON f.id=n.funcionario_id
        ORDER BY n.criado_em DESC LIMIT 100
    ''')
    return ok(notificacoes=ser_list(cur.fetchall()))

@app.route('/api/rh/notificacoes', methods=['POST'])
@rh_required
def api_notif_create():
    d = request.json or {}
    cur = db()
    cur.execute('INSERT INTO notificacoes (funcionario_id,titulo,mensagem) VALUES (%s,%s,%s)',
                (d.get('funcionario_id') or None, d['titulo'], d.get('mensagem','')))
    commit()
    return ok(id=cur.lastrowid)

# ══════════════════════════════════════════════════════════
# CONFIGURAÇÕES
# ══════════════════════════════════════════════════════════
@app.route('/api/rh/configuracoes', methods=['GET'])
@rh_required
def api_cfg_get():
    cur = db()
    cur.execute('SELECT chave, valor FROM configuracoes')
    return ok(config={r['chave']: r['valor'] for r in cur.fetchall()})

@app.route('/api/rh/configuracoes', methods=['POST'])
@rh_required
def api_cfg_set():
    d = request.json or {}
    cur = db()
    for chave, valor in d.items():
        cur.execute('''
            INSERT INTO configuracoes (chave,valor) VALUES (%s,%s)
            ON DUPLICATE KEY UPDATE valor=%s
        ''', (chave, valor, valor))
    commit()
    return ok()

# ══════════════════════════════════════════════════════════
# PONTO — TOTEM (sem JWT)
# ══════════════════════════════════════════════════════════
@app.route('/api/ponto/registrar-totem', methods=['POST'])
def api_ponto_totem():
    d   = request.json or {}
    fid = d.get('funcionario_id')
    if not fid: return err('funcionario_id obrigatório')
    cur = db()
    cur.execute('SELECT nome FROM funcionarios WHERE id=%s AND ativo=1', (fid,))
    func = cur.fetchone()
    if not func: return err('Funcionário não encontrado', 404)
    tipo  = proximo_tipo(fid, cur)
    agora = datetime.now()
    cur.execute('''
        INSERT INTO registros_ponto (funcionario_id,data,tipo,hora,origem)
        VALUES (%s,%s,%s,%s,'totem')
    ''', (fid, agora.date().isoformat(), tipo, agora.strftime('%H:%M:%S')))
    commit()
    return jsonify(nome=func['nome'], tipo=tipo, tipo_label=_LABELS.get(tipo,tipo),
                   hora=agora.strftime('%H:%M'), data=agora.strftime('%d/%m/%Y'))

# ══════════════════════════════════════════════════════════
# PONTO — WEB (com JWT)
# ══════════════════════════════════════════════════════════
@app.route('/api/ponto/registrar', methods=['POST'])
@func_required
def api_ponto_web():
    fid  = int(get_jwt_identity())
    d    = request.json or {}
    cur  = db()
    tipo = d.get('tipo') or proximo_tipo(fid, cur)
    agora = datetime.now()
    cur.execute('''
        INSERT INTO registros_ponto (funcionario_id,data,tipo,hora,origem)
        VALUES (%s,%s,%s,%s,'manual')
    ''', (fid, agora.date().isoformat(), tipo, agora.strftime('%H:%M:%S')))
    commit()
    return jsonify(tipo=tipo, tipo_label=_LABELS.get(tipo,tipo),
                   hora=agora.strftime('%H:%M'), data=agora.strftime('%d/%m/%Y'))

@app.route('/api/ponto/hoje')
@func_required
def api_ponto_hoje():
    fid  = int(get_jwt_identity())
    cur  = db()
    cur.execute('''
        SELECT tipo, TIME_FORMAT(hora,'%%H:%%i') AS hora, origem
        FROM registros_ponto WHERE funcionario_id=%s AND data=%s ORDER BY hora
    ''', (fid, date.today().isoformat()))
    return ok(registros=cur.fetchall())

# ══════════════════════════════════════════════════════════
# PORTAL FUNCIONÁRIO
# ══════════════════════════════════════════════════════════
@app.route('/api/meu-perfil')
@func_required
def api_meu_perfil():
    fid = int(get_jwt_identity())
    cur = db()
    cur.execute('''
        SELECT f.nome, f.cpf, f.email, f.cargo, f.tipo_contrato,
               d.nome AS departamento, t.nome AS turno
        FROM funcionarios f
        LEFT JOIN departamentos d ON d.id=f.departamento_id
        LEFT JOIN turnos t ON t.id=f.turno_id
        WHERE f.id=%s
    ''', (fid,))
    row = cur.fetchone()
    if not row: return err('Perfil não encontrado', 404)
    return jsonify(row)

@app.route('/api/meu-historico')
@func_required
def api_meu_historico():
    fid = int(get_jwt_identity())
    mes = int(request.args.get('mes', date.today().month))
    ano = int(request.args.get('ano', date.today().year))
    cur = db()

    cur.execute('''
        SELECT t.* FROM turnos t JOIN funcionarios f ON f.turno_id=t.id WHERE f.id=%s
    ''', (fid,))
    turno = ser(cur.fetchone() or {})
    regs  = registros_por_data(cur, fid, mes, ano)

    from collections import defaultdict
    por_dia = defaultdict(dict)
    for r in regs:
        por_dia[r['data']][r['tipo']] = r['hora']

    dias_pt = ['Segunda','Terça','Quarta','Quinta','Sexta','Sábado','Domingo']
    _, n_dias = calendar.monthrange(ano, mes)
    dias_list = []
    total_h = total_ext = 0.0
    dias_trab = faltas = 0

    for d in range(1, n_dias+1):
        data_ref = date(ano, mes, d)
        data_str = data_ref.strftime('%Y-%m-%d')
        pontos   = por_dia.get(data_str, {})
        ent = pontos.get('entrada')
        sai = pontos.get('saida')

        if data_ref.weekday() >= 5 and not ent:
            status = 'folga'; h_tot = h_ext = '—'
        elif not ent or not sai:
            if data_ref > date.today():
                status = 'futuro'; h_tot = h_ext = '—'
            else:
                status = 'falta'; faltas += 1; h_tot = h_ext = '—'
        else:
            fmt = '%H:%M:%S'
            try:
                delta = (datetime.strptime(str(sai)[:8], fmt) -
                         datetime.strptime(str(ent)[:8], fmt)).total_seconds()/3600
            except Exception:
                delta = 0.0
            if delta < 0: delta += 24
            sa = pontos.get('saida_almoco'); ra = pontos.get('retorno_almoco')
            if sa and ra:
                try:
                    alm = (datetime.strptime(str(ra)[:8], fmt) -
                           datetime.strptime(str(sa)[:8], fmt)).total_seconds()/3600
                    if alm < 0: alm += 24
                    delta -= alm
                except Exception:
                    pass
            dias_trab += 1; total_h += delta
            extra = delta - 8.0
            total_ext += max(0, extra)
            status = 'extra' if extra > 0.08 else ('incompleto' if extra < -0.08 else 'presente')
            h_tot = f"{int(delta)}h{int((delta%1)*60):02d}"
            h_ext = f"{int(extra)}h{int((abs(extra)%1)*60):02d}" if abs(extra) > 0.08 else '—'

        dias_list.append({
            'data': data_str, 'dia_semana': dias_pt[data_ref.weekday()],
            'entrada': str(pontos.get('entrada','—')),
            'saida_almoco': str(pontos.get('saida_almoco','—')),
            'retorno_almoco': str(pontos.get('retorno_almoco','—')),
            'saida': str(pontos.get('saida','—')),
            'total_horas': h_tot, 'horas_extras': h_ext, 'status': status,
        })

    resumo = {
        'dias_trabalhados': dias_trab,
        'horas_totais':  f"{int(total_h)}h{int((total_h%1)*60):02d}",
        'horas_extras':  f"{int(total_ext)}h{int((total_ext%1)*60):02d}",
        'faltas': faltas,
    }
    return ok(dias=dias_list, resumo=resumo)

@app.route('/api/meus-holerites')
@func_required
def api_meus_holerites():
    fid = int(get_jwt_identity())
    cur = db()
    cur.execute('''
        SELECT id, mes, ano, salario_bruto, total_descontos, salario_liquido, gerado_em
        FROM holerites WHERE funcionario_id=%s ORDER BY ano DESC, mes DESC
    ''', (fid,))
    rows = ser_list(cur.fetchall())
    for h in rows:
        h.setdefault('inss', 0); h.setdefault('irrf', 0); h.setdefault('total_beneficios', 0)
    return ok(holerites=rows)

@app.route('/api/meus-beneficios')
@func_required
def api_meus_beneficios():
    fid = int(get_jwt_identity())
    cur = db()
    cur.execute('''
        SELECT b.* FROM beneficios b
        JOIN funcionario_beneficios fb ON fb.beneficio_id=b.id
        WHERE fb.funcionario_id=%s AND fb.ativo=1
    ''', (fid,))
    return ok(beneficios=cur.fetchall())

@app.route('/api/minhas-solicitacoes', methods=['GET'])
@func_required
def api_minhas_sol_list():
    fid = int(get_jwt_identity())
    cur = db()
    cur.execute('SELECT * FROM solicitacoes WHERE funcionario_id=%s ORDER BY criado_em DESC', (fid,))
    return ok(solicitacoes=ser_list(cur.fetchall()))

@app.route('/api/minhas-solicitacoes', methods=['POST'])
@func_required
def api_minhas_sol_create():
    fid = int(get_jwt_identity())
    d   = request.json or {}
    cur = db()
    cur.execute('''
        INSERT INTO solicitacoes (funcionario_id,tipo,descricao,data_inicio,data_fim)
        VALUES (%s,%s,%s,%s,%s)
    ''', (fid, d.get('tipo','outros'), d.get('descricao',''),
          d.get('data_inicio') or None, d.get('data_fim') or None))
    commit()
    return ok(id=cur.lastrowid)

@app.route('/api/minhas-justificativas', methods=['GET'])
@func_required
def api_minhas_just_list():
    fid = int(get_jwt_identity())
    cur = db()
    cur.execute('SELECT * FROM justificativas WHERE funcionario_id=%s ORDER BY criado_em DESC', (fid,))
    return ok(justificativas=ser_list(cur.fetchall()))

@app.route('/api/minhas-justificativas', methods=['POST'])
@func_required
def api_minhas_just_create():
    fid    = int(get_jwt_identity())
    motivo = request.form.get('motivo','').strip()
    data_r = request.form.get('data_ref','')
    if not motivo or not data_r:
        return err('Data e motivo são obrigatórios')
    anexo_path = None
    anexo = request.files.get('anexo')
    if anexo and anexo.filename:
        os.makedirs(app.config['UPLOAD_ANEXOS'], exist_ok=True)
        ext  = os.path.splitext(anexo.filename)[1].lower()
        nome = f'just_{fid}_{data_r}{ext}'
        path = os.path.join(app.config['UPLOAD_ANEXOS'], nome)
        anexo.save(path)
        anexo_path = f'anexos/{nome}'
    cur = db()
    cur.execute('''
        INSERT INTO justificativas (funcionario_id,data_ref,motivo,anexo_path)
        VALUES (%s,%s,%s,%s)
    ''', (fid, data_r, motivo, anexo_path))
    commit()
    return ok(id=cur.lastrowid)

@app.route('/api/minhas-notificacoes', methods=['GET'])
@func_required
def api_minhas_notif():
    fid = int(get_jwt_identity())
    cur = db()
    cur.execute('''
        SELECT * FROM notificacoes
        WHERE funcionario_id=%s OR funcionario_id IS NULL
        ORDER BY criado_em DESC LIMIT 50
    ''', (fid,))
    return ok(notificacoes=ser_list(cur.fetchall()))

@app.route('/api/minhas-notificacoes/<int:nid>/lida', methods=['PUT'])
@func_required
def api_notif_lida(nid):
    cur = db()
    cur.execute('UPDATE notificacoes SET lida=1 WHERE id=%s', (nid,))
    commit()
    return ok()

# ══════════════════════════════════════════════════════════
# AGENDADOR
# ══════════════════════════════════════════════════════════
def job_mensal():
    agora = datetime.now()
    mes, ano = agora.month, agora.year
    with app.app_context():
        smtp_user = get_config('email_usuario')
        if not smtp_user: return
        cur = db()
        emp = empresa_info()
        cur.execute("SELECT id, nome, email FROM funcionarios WHERE ativo=1 AND email!=''")
        for func in cur.fetchall():
            try:
                pdf  = _gerar_holerite(func['id'], mes, ano)
                regs = registros_por_data(cur, func['id'], mes, ano)
                cur.execute('SELECT t.* FROM turnos t JOIN funcionarios f ON f.turno_id=t.id WHERE f.id=%s', (func['id'],))
                turno = ser(cur.fetchone() or {})
                xlsx = gerar_xlsx_ponto(regs, {**func, 'turno': turno}, emp, mes, ano)
                meses_pt = ['','Jan','Fev','Mar','Abr','Mai','Jun','Jul','Ago','Set','Out','Nov','Dez']
                msg = Message(
                    subject=f'SmartPonto — {meses_pt[mes]}/{ano}',
                    recipients=[func['email']], sender=smtp_user,
                    body=f"Olá {func['nome']},\n\nSegue ponto e holerite de {meses_pt[mes]}/{ano}.\n\n{emp['nome']}"
                )
                msg.attach(f'ponto_{mes:02d}_{ano}.xlsx',
                            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', xlsx)
                msg.attach(f'holerite_{mes:02d}_{ano}.pdf', 'application/pdf', pdf)
                mail.send(msg)
            except Exception as e:
                app.logger.error(f'Email {func["email"]}: {e}')

scheduler = BackgroundScheduler()
scheduler.add_job(job_mensal, 'cron', day=30, hour=8, minute=0)

# ══════════════════════════════════════════════════════════
# INICIALIZAÇÃO
# ══════════════════════════════════════════════════════════
if __name__ == '__main__':
    scheduler.start()
    app.run(host='127.0.0.1', port=8080, debug=False)
