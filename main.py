import hashlib
import hmac
import json
import os
import secrets
import time

import pymysql
import pymysql.cursors
import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

app = FastAPI()
API_PORT = 8002

DB_HOST = os.environ.get("TSII_DB_HOST", "127.0.0.1")
DB_PORT = int(os.environ.get("TSII_DB_PORT", "3306"))
DB_USER = os.environ.get("TSII_DB_USER", "root")
DB_PASSWORD = os.environ.get("TSII_DB_PASSWORD", "")
DB_NAME = "tsii_saas_master"

ADMIN_MASTER_SENHA = "tsii2026"
_sessoes_admin: dict[str, float] = {}
SESSAO_VALIDADE_SEGUNDOS = 60 * 60 * 8

@app.middleware("http")
async def add_no_cache_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

def get_db():
    return pymysql.connect(host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASSWORD, database=DB_NAME, autocommit=True)

def hash_senha(senha_texto_puro: str) -> str:
    salt = secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", senha_texto_puro.encode(), salt.encode(), 100_000)
    return f"{salt}${h.hex()}"

def verificar_senha(senha_texto_puro: str, hash_salvo: str) -> bool:
    if not hash_salvo or "$" not in hash_salvo: return False
    salt, hash_esperado = hash_salvo.split("$", 1)
    h = hashlib.pbkdf2_hmac("sha256", senha_texto_puro.encode(), salt.encode(), 100_000)
    return hmac.compare_digest(h.hex(), hash_esperado)

def exigir_admin(authorization: str = Header(default=None)):
    if not authorization or not authorization.startswith("Bearer "): raise HTTPException(status_code=401)
    token = authorization.removeprefix("Bearer ").strip()
    if not _sessoes_admin.get(token) or _sessoes_admin[token] < time.time(): raise HTTPException(status_code=401)
    return True

def verificar_autorizacao(cliente_id: int, request: Request, token_query: str = None) -> bool:
    token_to_check = token_query or request.query_params.get("token")
    auth = request.headers.get("Authorization")
    if auth and auth.startswith("Bearer "):
        t = auth.removeprefix("Bearer ").strip()
        if _sessoes_admin.get(t) and _sessoes_admin[t] > time.time(): return True
        if not token_to_check: token_to_check = t

    if token_to_check:
        db = get_db()
        try:
            cursor = db.cursor()
            cursor.execute("SELECT admin_token, cms_habilitado FROM clientes WHERE id=%s", (cliente_id,))
            row = cursor.fetchone()
            if row and row[0] and hmac.compare_digest(token_to_check, row[0]):
                if request.method in ["POST", "PUT", "DELETE"] and "contato" not in request.url.path and "ouvidoria" not in request.url.path and "nps" not in request.url.path:
                    if row[1] == 0: return False
                return True
        finally:
            db.close()
    return False

@app.post("/admin/login")
async def admin_login(request: Request):
    body = await request.json()
    senha = (body or {}).get("senha", "")
    if not hmac.compare_digest(senha, ADMIN_MASTER_SENHA): raise HTTPException(status_code=401)
    token = secrets.token_hex(32)
    _sessoes_admin[token] = time.time() + SESSAO_VALIDADE_SEGUNDOS
    return {"token": token}

def add_column_if_not_exists(cursor, table, column, definition):
    try:
        cursor.execute(f"SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA='{DB_NAME}' AND TABLE_NAME='{table}' AND COLUMN_NAME='{column}'")
        if not cursor.fetchone():
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    except Exception as e:
        print(f"Aviso ao verificar coluna {column} na tabela {table}: {e}")

def ensure_schema():
    try:
        conn = pymysql.connect(host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASSWORD)
        cursor = conn.cursor()
        cursor.execute(f"CREATE DATABASE IF NOT EXISTS {DB_NAME}")
        cursor.execute(f"USE {DB_NAME}")
        
        # Criação das Tabelas Base
        cursor.execute("""CREATE TABLE IF NOT EXISTS clientes (id INT AUTO_INCREMENT PRIMARY KEY, nome VARCHAR(255) NOT NULL, dominio VARCHAR(255) NOT NULL UNIQUE)""")
        cursor.execute("CREATE TABLE IF NOT EXISTS modulos (id INT AUTO_INCREMENT PRIMARY KEY, nome_exibicao VARCHAR(255) NOT NULL, chave_tecnica VARCHAR(100) NOT NULL UNIQUE)")
        cursor.execute("CREATE TABLE IF NOT EXISTS permissoes (id INT AUTO_INCREMENT PRIMARY KEY, cliente_id INT NOT NULL, modulo_id INT NOT NULL, status_ativo INT DEFAULT 1)")
        cursor.execute("CREATE TABLE IF NOT EXISTS servicos (id INT AUTO_INCREMENT PRIMARY KEY, cliente_id INT NOT NULL, titulo VARCHAR(255) NOT NULL, descricao TEXT, icone VARCHAR(100), imagem LONGTEXT, status VARCHAR(20) DEFAULT 'publicado', ordem INT DEFAULT 0)")
        cursor.execute("CREATE TABLE IF NOT EXISTS noticias (id INT AUTO_INCREMENT PRIMARY KEY, cliente_id INT NOT NULL, titulo VARCHAR(255) NOT NULL, conteudo TEXT NOT NULL, imagem LONGTEXT, categoria VARCHAR(100), status VARCHAR(20) DEFAULT 'publicado', destaque INT DEFAULT 0, data_criacao TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
        cursor.execute("CREATE TABLE IF NOT EXISTS notificacoes (id INT AUTO_INCREMENT PRIMARY KEY, cliente_id INT NOT NULL, titulo VARCHAR(255), mensagem TEXT, tipo VARCHAR(50), icone VARCHAR(50), status VARCHAR(20) DEFAULT 'publicado', data_criacao TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
        cursor.execute("CREATE TABLE IF NOT EXISTS transparencia (id INT AUTO_INCREMENT PRIMARY KEY, cliente_id INT NOT NULL, titulo VARCHAR(255) NOT NULL, descricao TEXT, arquivo_url LONGTEXT, capa_url LONGTEXT, status VARCHAR(20) DEFAULT 'publicado')")
        cursor.execute("CREATE TABLE IF NOT EXISTS ouvidoria (id INT AUTO_INCREMENT PRIMARY KEY, cliente_id INT NOT NULL, mensagem TEXT NOT NULL, data_envio TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
        cursor.execute("CREATE TABLE IF NOT EXISTS nps (id INT AUTO_INCREMENT PRIMARY KEY, cliente_id INT NOT NULL, nome_cliente VARCHAR(255), nota INT, comentario TEXT, foto_url LONGTEXT, status VARCHAR(20) DEFAULT 'pendente', data_envio TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
        cursor.execute("CREATE TABLE IF NOT EXISTS contato_msgs (id INT AUTO_INCREMENT PRIMARY KEY, cliente_id INT NOT NULL, nome VARCHAR(255), email VARCHAR(255), mensagem TEXT, lida INT DEFAULT 0, data_envio TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
        cursor.execute("CREATE TABLE IF NOT EXISTS chatbot_fluxos (id INT AUTO_INCREMENT PRIMARY KEY, cliente_id INT NOT NULL, step_key VARCHAR(100), mensagem TEXT, botoes_json TEXT)")

        # MIGRATIONS AGRESSIVAS - Resolve a falta de colunas no banco antigo
        add_column_if_not_exists(cursor, 'clientes', 'plano', "VARCHAR(50) DEFAULT 'Basico'")
        add_column_if_not_exists(cursor, 'clientes', 'admin_token', "VARCHAR(255)")
        add_column_if_not_exists(cursor, 'clientes', 'painel_adm_senha', "VARCHAR(255)")
        add_column_if_not_exists(cursor, 'clientes', 'login_habilitado', "INT DEFAULT 1")
        add_column_if_not_exists(cursor, 'clientes', 'cms_habilitado', "INT DEFAULT 1")
        add_column_if_not_exists(cursor, 'clientes', 'usuario_login', "VARCHAR(255) DEFAULT 'admin'")
        add_column_if_not_exists(cursor, 'clientes', 'layout_order', "TEXT")
        add_column_if_not_exists(cursor, 'clientes', 'textos_customizados', "LONGTEXT")
        add_column_if_not_exists(cursor, 'clientes', 'contatos_json', "TEXT")
        add_column_if_not_exists(cursor, 'clientes', 'cor_primaria', "VARCHAR(50) DEFAULT '#0a192f'")
        add_column_if_not_exists(cursor, 'clientes', 'cor_secundaria', "VARCHAR(50) DEFAULT '#0ea5e9'")
        add_column_if_not_exists(cursor, 'clientes', 'hero_imagem_url', "LONGTEXT")
        add_column_if_not_exists(cursor, 'clientes', 'logo_url', "LONGTEXT")
        add_column_if_not_exists(cursor, 'clientes', 'slogan', "TEXT")
        add_column_if_not_exists(cursor, 'clientes', 'texto_sobre', "TEXT")
        add_column_if_not_exists(cursor, 'clientes', 'telefone', "VARCHAR(100)")
        add_column_if_not_exists(cursor, 'clientes', 'whatsapp', "VARCHAR(255)")
        add_column_if_not_exists(cursor, 'clientes', 'email_contato', "VARCHAR(255)")
        add_column_if_not_exists(cursor, 'clientes', 'pdf_url', "LONGTEXT")
        add_column_if_not_exists(cursor, 'clientes', 'pdf_nome', "VARCHAR(255)")

        add_column_if_not_exists(cursor, 'servicos', 'status', "VARCHAR(20) DEFAULT 'publicado'")
        add_column_if_not_exists(cursor, 'servicos', 'imagem', "LONGTEXT")
        
        add_column_if_not_exists(cursor, 'noticias', 'conteudo', "TEXT")
        add_column_if_not_exists(cursor, 'noticias', 'categoria', "VARCHAR(100) DEFAULT 'Geral'")
        add_column_if_not_exists(cursor, 'noticias', 'status', "VARCHAR(20) DEFAULT 'publicado'")
        add_column_if_not_exists(cursor, 'noticias', 'destaque', "INT DEFAULT 0")
        add_column_if_not_exists(cursor, 'noticias', 'data_criacao', "TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
        
        add_column_if_not_exists(cursor, 'notificacoes', 'status', "VARCHAR(20) DEFAULT 'publicado'")
        add_column_if_not_exists(cursor, 'notificacoes', 'data_criacao', "TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
        
        add_column_if_not_exists(cursor, 'transparencia', 'descricao', "TEXT")
        add_column_if_not_exists(cursor, 'transparencia', 'capa_url', "LONGTEXT")
        add_column_if_not_exists(cursor, 'transparencia', 'status', "VARCHAR(20) DEFAULT 'publicado'")
        
        add_column_if_not_exists(cursor, 'nps', 'comentario', "TEXT")
        add_column_if_not_exists(cursor, 'nps', 'foto_url', "LONGTEXT")
        add_column_if_not_exists(cursor, 'nps', 'status', "VARCHAR(20) DEFAULT 'pendente'")
        add_column_if_not_exists(cursor, 'nps', 'data_envio', "TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
        
        add_column_if_not_exists(cursor, 'contato_msgs', 'lida', "INT DEFAULT 0")

        # Insere Módulos Padrões
        modulos = [('Soluções & Serviços', 'mod_servicos'), ('Mídia & Notícias', 'mod_noticias'), ('Portal da Transparência', 'mod_transparencia'), ('Assistente IA (Chatbot)', 'mod_chatbot'), ('Avisos e Notificações', 'mod_notificacoes'), ('Recrutamento (RH)', 'mod_trabalhe_conosco'), ('Ouvidoria Segura', 'mod_ouvidoria'), ('Depoimentos (NPS)', 'mod_nps'), ('Acesso CMS / Restrito', 'mod_intranet')]
        for nome, chave in modulos: cursor.execute("INSERT IGNORE INTO modulos (nome_exibicao, chave_tecnica) VALUES (%s, %s)", (nome, chave))
        
        # Garante Nó inicial do Chat
        cursor.execute("INSERT IGNORE INTO chatbot_fluxos (cliente_id, step_key, mensagem, botoes_json) SELECT id, 'inicio', 'Olá! Como posso ajudar?', '[{\"label\": \"Falar com atendente\", \"next_step\": \"atendente\"}]' FROM clientes WHERE id NOT IN (SELECT cliente_id FROM chatbot_fluxos WHERE step_key='inicio')")

        conn.commit()
        conn.close()
        print("✅ Banco Enterprise Operacional (Todas as colunas atualizadas)!")
    except Exception as e: print("Erro crítico no setup:", e)

ensure_schema()

# ================= GESTÃO DE CLIENTES E ACESSOS =================
@app.get("/admin/dashboard")
def get_dashboard_metrics(_: bool = Depends(exigir_admin)):
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("SELECT COUNT(*) FROM clientes")
        total_clientes = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM contato_msgs")
        total_mensagens = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM nps")
        total_avaliacoes = cursor.fetchone()[0]
        return {"total_clientes": total_clientes, "total_mensagens": total_mensagens, "total_avaliacoes": total_avaliacoes}
    finally:
        db.close()

@app.get("/clientes")
def listar_clientes(_: bool = Depends(exigir_admin)):
    db = get_db()
    try:
        cursor = db.cursor(pymysql.cursors.DictCursor)
        cursor.execute("SELECT id, nome, dominio, plano, login_habilitado, cms_habilitado FROM clientes")
        return cursor.fetchall()
    finally:
        db.close()

@app.post("/clientes")
async def criar_cliente(request: Request, _: bool = Depends(exigir_admin)):
    body = await request.json()
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("INSERT INTO clientes (nome, dominio) VALUES (%s, %s)", (body.get("nome"), body.get("dominio")))
        return {"status": "criado"}
    finally:
        db.close()

@app.delete("/clientes/{cliente_id}")
def deletar_cliente(cliente_id: int, _: bool = Depends(exigir_admin)):
    db = get_db()
    try:
        cursor = db.cursor()
        tabelas = ['permissoes', 'servicos', 'noticias', 'notificacoes', 'transparencia', 'ouvidoria', 'nps', 'contato_msgs', 'chatbot_fluxos']
        for t in tabelas:
            try: cursor.execute(f"DELETE FROM {t} WHERE cliente_id = %s", (cliente_id,))
            except: pass
        cursor.execute("DELETE FROM clientes WHERE id = %s", (cliente_id,))
        return {"status": "deletado"}
    finally:
        db.close()

@app.put("/cliente/{cliente_id}/acesso")
async def update_acesso(cliente_id: int, request: Request, _: bool = Depends(exigir_admin)):
    body = await request.json()
    db = get_db()
    try:
        cursor = db.cursor()
        updates = []
        values = []
        if 'login_habilitado' in body:
            updates.append("login_habilitado=%s"); values.append(int(body['login_habilitado']))
        if 'cms_habilitado' in body:
            updates.append("cms_habilitado=%s"); values.append(int(body['cms_habilitado']))
        if 'usuario_login' in body:
            updates.append("usuario_login=%s"); values.append(body['usuario_login'])
        if body.get('senha_nova'):
            updates.append("painel_adm_senha=%s"); values.append(hash_senha(body['senha_nova']))
            
        if updates:
            q = f"UPDATE clientes SET {', '.join(updates)} WHERE id=%s"
            values.append(cliente_id)
            cursor.execute(q, tuple(values))
        return {"status": "ok"}
    finally:
        db.close()

@app.put("/cliente/{cliente_id}/plano")
async def alterar_plano(cliente_id: int, request: Request, _: bool = Depends(exigir_admin)):
    body = await request.json()
    plano = body.get("plano", "Basico")
    matriz = {
        "Basico": ['mod_servicos', 'mod_intranet'],
        "Profissional": ['mod_servicos', 'mod_noticias', 'mod_nps', 'mod_notificacoes', 'mod_intranet'],
        "Premium": ['mod_servicos', 'mod_noticias', 'mod_transparencia', 'mod_chatbot', 'mod_trabalhe_conosco', 'mod_ouvidoria', 'mod_nps', 'mod_notificacoes', 'mod_intranet']
    }
    liberados = matriz.get(plano, [])
    
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("UPDATE clientes SET plano = %s WHERE id = %s", (plano, cliente_id))
        cursor.execute("SELECT id, chave_tecnica FROM modulos")
        for mod_id, chave in cursor.fetchall():
            status = 1 if chave in liberados else 0
            cursor.execute("SELECT id FROM permissoes WHERE cliente_id=%s AND modulo_id=%s", (cliente_id, mod_id))
            if cursor.fetchone(): cursor.execute("UPDATE permissoes SET status_ativo=%s WHERE cliente_id=%s AND modulo_id=%s", (status, cliente_id, mod_id))
            else: cursor.execute("INSERT INTO permissoes (cliente_id, modulo_id, status_ativo) VALUES (%s, %s, %s)", (cliente_id, mod_id, status))
        return {"status": "ok", "plano": plano}
    finally:
        db.close()

@app.get("/cliente/{cliente_id}/permissoes")
def get_permissoes(cliente_id: int):
    db = get_db()
    try:
        cursor = db.cursor(pymysql.cursors.DictCursor)
        cursor.execute("SELECT id as modulo_id, nome_exibicao, chave_tecnica FROM modulos")
        modulos = cursor.fetchall()
        cursor.execute("SELECT modulo_id, status_ativo FROM permissoes WHERE cliente_id = %s", (cliente_id,))
        perm = {p['modulo_id']: p['status_ativo'] for p in cursor.fetchall()}
        for m in modulos: m['status_ativo'] = perm.get(m['modulo_id'], 0)
        return {"modulos_liberados": modulos}
    finally:
        db.close()

@app.put("/cliente/{cliente_id}/permissoes")
async def update_permissao(cliente_id: int, request: Request, _: bool = Depends(exigir_admin)):
    mod = await request.json()
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("SELECT id FROM permissoes WHERE cliente_id=%s AND modulo_id=%s", (cliente_id, mod.get('modulo_id')))
        if cursor.fetchone(): cursor.execute("UPDATE permissoes SET status_ativo=%s WHERE cliente_id=%s AND modulo_id=%s", (mod.get('status_ativo'), cliente_id, mod.get('modulo_id')))
        else: cursor.execute("INSERT INTO permissoes (cliente_id, modulo_id, status_ativo) VALUES (%s, %s, %s)", (cliente_id, mod.get('modulo_id'), mod.get('status_ativo')))
        return {"status": "ok"}
    finally:
        db.close()

@app.put("/cliente/{cliente_id}/config-site")
async def save_site(cliente_id: int, request: Request, token: str = None):
    config = await request.json()
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("""
            UPDATE clientes SET nome=%s, slogan=%s, texto_sobre=%s, telefone=%s, whatsapp=%s, email_contato=%s, 
            pdf_url=%s, pdf_nome=%s, hero_imagem_url=%s, logo_url=%s, cor_primaria=%s, cor_secundaria=%s, 
            layout_order=%s, textos_customizados=%s, contatos_json=%s WHERE id=%s
        """, (config.get('nome_empresa'), config.get('slogan'), config.get('texto_sobre'), config.get('telefone'), config.get('whatsapp'), config.get('email_contato'), config.get('pdf_url'), config.get('pdf_nome'), config.get('hero_imagem_url'), config.get('logo_url'), config.get('cor_primaria'), config.get('cor_secundaria'), config.get('layout_order'), config.get('textos_customizados'), config.get('contatos_json'), cliente_id))
        return {"status": "ok"}
    finally:
        db.close()

@app.get("/cliente/{cliente_id}/config-site")
def get_site(cliente_id: int, token: str = None):
    db = get_db()
    try:
        cursor = db.cursor(pymysql.cursors.DictCursor)
        cursor.execute("SELECT * FROM clientes WHERE id = %s", (cliente_id,))
        res = cursor.fetchone()
        if res:
            res['nome_empresa'] = res.get('nome') or ''
            res['admin_autorizado'] = bool(token and hmac.compare_digest(token, res.get('admin_token') or ''))
            res.pop('painel_adm_senha', None)
            return res
        return {}
    finally:
        db.close()

@app.post("/cliente/{cliente_id}/login-admin")
async def login_admin(cliente_id: int, request: Request):
    body = await request.json()
    usuario = body.get("usuario", "").strip()
    senha = body.get("senha", "").strip()
    
    db = get_db()
    try:
        cursor = db.cursor(pymysql.cursors.DictCursor)
        cursor.execute("SELECT usuario_login, painel_adm_senha, admin_token, login_habilitado, cms_habilitado FROM clientes WHERE id = %s", (cliente_id,))
        cliente = cursor.fetchone() or {}
        
        if not cliente: return {"ok": False, "msg": "Cliente não encontrado."}
        if cliente.get("login_habilitado") == 0: return {"ok": False, "msg": "Acesso desativado pela Administração."}
        
        usuario_db = cliente.get("usuario_login") or "admin"
        if usuario and usuario != usuario_db: return {"ok": False, "msg": "Usuário incorreto."}
        
        hash_salvo = cliente.get("painel_adm_senha") or ""
        token = cliente.get("admin_token") or secrets.token_hex(16)
        
        if not hash_salvo and senha == "123456":
            cursor.execute("UPDATE clientes SET admin_token = %s WHERE id = %s", (token, cliente_id))
            return {"ok": True, "token": token, "cms_habilitado": cliente.get("cms_habilitado")}
        
        if verificar_senha(senha, hash_salvo):
            if not cliente.get("admin_token"):
                cursor.execute("UPDATE clientes SET admin_token = %s WHERE id = %s", (token, cliente_id))
            return {"ok": True, "token": token, "cms_habilitado": cliente.get("cms_habilitado")}
            
        return {"ok": False, "msg": "Senha Incorreta"}
    finally:
        db.close()

@app.post("/cliente/{cliente_id}/gerar-token-admin")
def gerar_token_admin(cliente_id: int, _: bool = Depends(exigir_admin)):
    token = secrets.token_hex(16)
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("UPDATE clientes SET admin_token = %s WHERE id = %s", (token, cliente_id))
        return {"token": token}
    finally:
        db.close()

# ================= MÓDULOS DE CONTEÚDO (ADMIN VS PUBLIC) =================

@app.get("/cliente/{cliente_id}/servicos_admin")
def listar_servicos_admin(cliente_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    db = get_db()
    try:
        cursor = db.cursor(pymysql.cursors.DictCursor)
        cursor.execute("SELECT * FROM servicos WHERE cliente_id = %s ORDER BY ordem ASC, id DESC", (cliente_id,))
        return cursor.fetchall()
    finally:
        db.close()

@app.get("/cliente/{cliente_id}/servicos")
def listar_servicos_publicos(cliente_id: int):
    db = get_db()
    try:
        cursor = db.cursor(pymysql.cursors.DictCursor)
        cursor.execute("SELECT * FROM servicos WHERE cliente_id = %s AND status = 'publicado' ORDER BY ordem ASC, id DESC", (cliente_id,))
        return cursor.fetchall()
    finally:
        db.close()

@app.post("/cliente/{cliente_id}/servicos")
async def criar_servico(cliente_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    body = await request.json()
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("INSERT INTO servicos (cliente_id, titulo, descricao, icone, imagem, status) VALUES (%s, %s, %s, %s, %s, %s)", 
                       (cliente_id, body.get('titulo',''), body.get('descricao',''), body.get('icone','ph-check-circle'), body.get('imagem',''), body.get('status','publicado')))
        return {"status": "criado"}
    finally:
        db.close()

@app.put("/cliente/{cliente_id}/servicos/{item_id}")
async def editar_servico(cliente_id: int, item_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    body = await request.json()
    db = get_db()
    try:
        cursor = db.cursor()
        if body.get('imagem') and len(body.get('imagem')) > 10:
            cursor.execute("UPDATE servicos SET titulo=%s, descricao=%s, icone=%s, imagem=%s, status=%s WHERE id=%s AND cliente_id=%s", 
                           (body.get('titulo'), body.get('descricao'), body.get('icone','ph-check-circle'), body.get('imagem'), body.get('status', 'publicado'), item_id, cliente_id))
        else:
            cursor.execute("UPDATE servicos SET titulo=%s, descricao=%s, icone=%s, status=%s WHERE id=%s AND cliente_id=%s", 
                           (body.get('titulo'), body.get('descricao'), body.get('icone','ph-check-circle'), body.get('status', 'publicado'), item_id, cliente_id))
        return {"status": "ok"}
    finally:
        db.close()

@app.delete("/cliente/{cliente_id}/servicos/{item_id}")
async def deletar_servico(cliente_id: int, item_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("DELETE FROM servicos WHERE id=%s AND cliente_id=%s", (item_id, cliente_id))
        return {"status": "ok"}
    finally:
        db.close()

# --- NOTÍCIAS ---
@app.get("/cliente/{cliente_id}/noticias_admin")
def listar_noticias_admin(cliente_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    db = get_db()
    try:
        cursor = db.cursor(pymysql.cursors.DictCursor)
        cursor.execute("SELECT id, titulo, conteudo, imagem, status, DATE_FORMAT(data_criacao, '%%d/%%m/%%Y') as data_fmt FROM noticias WHERE cliente_id = %s ORDER BY id DESC", (cliente_id,))
        return cursor.fetchall()
    finally:
        db.close()

@app.get("/cliente/{cliente_id}/noticias")
def listar_noticias_publico(cliente_id: int):
    db = get_db()
    try:
        cursor = db.cursor(pymysql.cursors.DictCursor)
        cursor.execute("SELECT id, titulo, conteudo, imagem, DATE_FORMAT(data_criacao, '%%d/%%m/%%Y') as data_fmt FROM noticias WHERE cliente_id = %s AND status='publicado' ORDER BY id DESC", (cliente_id,))
        return cursor.fetchall()
    finally:
        db.close()

@app.post("/cliente/{cliente_id}/noticias")
async def criar_noticia(cliente_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    body = await request.json()
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("INSERT INTO noticias (cliente_id, titulo, conteudo, imagem, status) VALUES (%s, %s, %s, %s, %s)", (cliente_id, body.get('titulo'), body.get('conteudo'), body.get('imagem',''), body.get('status','publicado')))
        return {"status": "criado"}
    finally:
        db.close()

@app.put("/cliente/{cliente_id}/noticias/{item_id}")
async def editar_noticia(cliente_id: int, item_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    body = await request.json()
    db = get_db()
    try:
        cursor = db.cursor()
        if body.get('imagem') and len(body.get('imagem')) > 10:
            cursor.execute("UPDATE noticias SET titulo=%s, conteudo=%s, imagem=%s, status=%s WHERE id=%s AND cliente_id=%s", (body.get('titulo'), body.get('conteudo'), body.get('imagem'), body.get('status', 'publicado'), item_id, cliente_id))
        else:
            cursor.execute("UPDATE noticias SET titulo=%s, conteudo=%s, status=%s WHERE id=%s AND cliente_id=%s", (body.get('titulo'), body.get('conteudo'), body.get('status', 'publicado'), item_id, cliente_id))
        return {"status": "ok"}
    finally:
        db.close()

@app.delete("/cliente/{cliente_id}/noticias/{item_id}")
async def deletar_noticia(cliente_id: int, item_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("DELETE FROM noticias WHERE id=%s AND cliente_id=%s", (item_id, cliente_id))
        return {"status": "ok"}
    finally:
        db.close()

# --- TRANSPARÊNCIA ---
@app.get("/cliente/{cliente_id}/transparencia_admin")
def listar_transparencia_admin(cliente_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    db = get_db()
    try:
        cursor = db.cursor(pymysql.cursors.DictCursor)
        cursor.execute("SELECT id, titulo, descricao, arquivo_url, capa_url, status FROM transparencia WHERE cliente_id = %s ORDER BY id DESC", (cliente_id,))
        return cursor.fetchall()
    finally:
        db.close()

@app.get("/cliente/{cliente_id}/transparencia")
def listar_transparencia_publica(cliente_id: int):
    db = get_db()
    try:
        cursor = db.cursor(pymysql.cursors.DictCursor)
        cursor.execute("SELECT id, titulo, descricao, arquivo_url, capa_url FROM transparencia WHERE cliente_id = %s AND status='publicado' ORDER BY id DESC", (cliente_id,))
        return cursor.fetchall()
    finally:
        db.close()

@app.post("/cliente/{cliente_id}/transparencia")
async def add_transparencia(cliente_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    body = await request.json()
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("INSERT INTO transparencia (cliente_id, titulo, descricao, arquivo_url, capa_url, status) VALUES (%s, %s, %s, %s, %s, %s)", (cliente_id, body.get('titulo'), body.get('descricao',''), body.get('arquivo_url'), body.get('capa_url',''), body.get('status','publicado')))
        return {"status": "criado"}
    finally:
        db.close()

@app.put("/cliente/{cliente_id}/transparencia/{item_id}")
async def editar_transparencia(cliente_id: int, item_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    body = await request.json()
    db = get_db()
    try:
        cursor = db.cursor()
        q = "UPDATE transparencia SET titulo=%s, descricao=%s, status=%s"
        v = [body.get('titulo'), body.get('descricao',''), body.get('status','publicado')]
        if body.get('arquivo_url') and len(body.get('arquivo_url')) > 10:
            q += ", arquivo_url=%s"; v.append(body.get('arquivo_url'))
        if body.get('capa_url') and len(body.get('capa_url')) > 10:
            q += ", capa_url=%s"; v.append(body.get('capa_url'))
        q += " WHERE id=%s AND cliente_id=%s"; v.extend([item_id, cliente_id])
        cursor.execute(q, tuple(v))
        return {"status": "ok"}
    finally:
        db.close()

@app.delete("/cliente/{cliente_id}/transparencia/{item_id}")
async def deletar_transparencia(cliente_id: int, item_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("DELETE FROM transparencia WHERE id=%s AND cliente_id=%s", (item_id, cliente_id))
        return {"status": "ok"}
    finally:
        db.close()

# --- NOTIFICAÇÕES GLOBAIS ---
@app.get("/cliente/{cliente_id}/notificacoes_admin")
def listar_notificacoes_admin(cliente_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    db = get_db()
    try:
        cursor = db.cursor(pymysql.cursors.DictCursor)
        cursor.execute("SELECT id, titulo, mensagem, tipo, icone, status, DATE_FORMAT(data_criacao, '%%d/%%m/%%Y') as data_fmt FROM notificacoes WHERE cliente_id = %s ORDER BY id DESC", (cliente_id,))
        return cursor.fetchall()
    finally:
        db.close()

@app.get("/cliente/{cliente_id}/notificacoes")
def listar_notificacoes_publicas(cliente_id: int):
    db = get_db()
    try:
        cursor = db.cursor(pymysql.cursors.DictCursor)
        cursor.execute("SELECT id, titulo, mensagem, tipo, icone, DATE_FORMAT(data_criacao, '%%d/%%m/%%Y') as data_fmt FROM notificacoes WHERE cliente_id = %s AND status='publicado' ORDER BY id DESC", (cliente_id,))
        return cursor.fetchall()
    finally:
        db.close()

@app.post("/cliente/{cliente_id}/notificacoes")
async def criar_notificacao(cliente_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    body = await request.json()
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("INSERT INTO notificacoes (cliente_id, titulo, mensagem, tipo, icone, status) VALUES (%s, %s, %s, %s, %s, %s)", (cliente_id, body.get('titulo'), body.get('mensagem'), body.get('tipo', 'info'), body.get('icone', 'ph-bell'), body.get('status','publicado')))
        return {"status": "criado"}
    finally:
        db.close()

@app.put("/cliente/{cliente_id}/notificacoes/{item_id}")
async def editar_notificacao(cliente_id: int, item_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    body = await request.json()
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("UPDATE notificacoes SET titulo=%s, mensagem=%s, tipo=%s, icone=%s, status=%s WHERE id=%s AND cliente_id=%s", (body.get('titulo'), body.get('mensagem'), body.get('tipo', 'info'), body.get('icone', 'ph-bell'), body.get('status', 'publicado'), item_id, cliente_id))
        return {"status": "ok"}
    finally:
        db.close()

@app.delete("/cliente/{cliente_id}/notificacoes/{item_id}")
async def deletar_notificacao(cliente_id: int, item_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("DELETE FROM notificacoes WHERE id=%s AND cliente_id=%s", (item_id, cliente_id))
        return {"status": "ok"}
    finally:
        db.close()

# ================= AVALIAÇÕES (NPS CURADORIA) =================
@app.get("/cliente/{cliente_id}/nps")
def listar_nps(cliente_id: int):
    # Cliente Final enxerga apenas os APROVADOS e a data formatada segura
    db = get_db()
    try:
        cursor = db.cursor(pymysql.cursors.DictCursor)
        cursor.execute("SELECT id, nota, comentario, nome_cliente, foto_url, DATE_FORMAT(data_envio, '%%d/%%m/%%Y') as data_formatada FROM nps WHERE cliente_id = %s AND status = 'aprovado' ORDER BY id DESC LIMIT 20", (cliente_id,))
        return cursor.fetchall()
    finally:
        db.close()

@app.get("/cliente/{cliente_id}/nps_admin")
def listar_nps_admin(cliente_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    db = get_db()
    try:
        cursor = db.cursor(pymysql.cursors.DictCursor)
        cursor.execute("SELECT id, nota, comentario, nome_cliente, status, DATE_FORMAT(data_envio, '%%d/%%m/%%Y %%H:%%i') as data_envio FROM nps WHERE cliente_id = %s ORDER BY id DESC", (cliente_id,))
        return cursor.fetchall()
    finally:
        db.close()

@app.put("/cliente/{cliente_id}/nps/{item_id}/aprovar")
async def aprovar_nps(cliente_id: int, item_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("UPDATE nps SET status='aprovado' WHERE id=%s AND cliente_id=%s", (item_id, cliente_id))
        return {"status": "ok"}
    finally:
        db.close()

@app.put("/cliente/{cliente_id}/nps/{item_id}/reprovar")
async def reprovar_nps(cliente_id: int, item_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("UPDATE nps SET status='reprovado' WHERE id=%s AND cliente_id=%s", (item_id, cliente_id))
        return {"status": "ok"}
    finally:
        db.close()

@app.post("/cliente/{cliente_id}/nps")
async def criar_nps(cliente_id: int, request: Request):
    body = await request.json()
    db = get_db()
    try:
        cursor = db.cursor()
        status_inserido = body.get('status', 'pendente')
        cursor.execute("INSERT INTO nps (cliente_id, nota, comentario, nome_cliente, foto_url, status) VALUES (%s, %s, %s, %s, %s, %s)", (cliente_id, int(body.get('nota', 5)), body.get('comentario',''), body.get('nome', 'Anônimo').strip(), body.get('foto_url', ''), status_inserido))
        return {"status": "enviado"}
    finally:
        db.close()

@app.delete("/cliente/{cliente_id}/nps/{item_id}")
async def deletar_nps(cliente_id: int, item_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("DELETE FROM nps WHERE id=%s AND cliente_id=%s", (item_id, cliente_id))
        return {"status": "ok"}
    finally:
        db.close()

# ================= MENSAGENS E OUVIDORIA =================
@app.get("/cliente/{cliente_id}/mensagens_contato")
def listar_contatos(cliente_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    db = get_db()
    try:
        cursor = db.cursor(pymysql.cursors.DictCursor)
        cursor.execute("SELECT id, nome, email, mensagem, DATE_FORMAT(data_envio, '%%d/%%m/%%Y %%H:%%i') as data_envio FROM contato_msgs WHERE cliente_id = %s ORDER BY id DESC", (cliente_id,))
        return cursor.fetchall()
    finally:
        db.close()

@app.post("/cliente/{cliente_id}/contato")
async def criar_contato(cliente_id: int, request: Request):
    body = await request.json()
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("INSERT INTO contato_msgs (cliente_id, nome, email, mensagem) VALUES (%s, %s, %s, %s)", (cliente_id, body.get('nome',''), body.get('email',''), body.get('mensagem','')))
        return {"status": "enviado"}
    finally:
        db.close()

@app.delete("/cliente/{cliente_id}/contato/{item_id}")
async def deletar_contato(cliente_id: int, item_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("DELETE FROM contato_msgs WHERE id=%s AND cliente_id=%s", (item_id, cliente_id))
        return {"status": "ok"}
    finally:
        db.close()

@app.get("/cliente/{cliente_id}/ouvidoria")
def listar_ouvidoria(cliente_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    db = get_db()
    try:
        cursor = db.cursor(pymysql.cursors.DictCursor)
        cursor.execute("SELECT id, mensagem, DATE_FORMAT(data_envio, '%%d/%%m/%%Y %%H:%%i') as data_envio FROM ouvidoria WHERE cliente_id = %s ORDER BY id DESC", (cliente_id,))
        return cursor.fetchall()
    finally:
        db.close()

@app.post("/cliente/{cliente_id}/ouvidoria")
async def criar_ouvidoria(cliente_id: int, request: Request):
    body = await request.json()
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("INSERT INTO ouvidoria (cliente_id, mensagem) VALUES (%s, %s)", (cliente_id, body.get('mensagem','')))
        return {"status": "enviado"}
    finally:
        db.close()

@app.delete("/cliente/{cliente_id}/ouvidoria/{item_id}")
async def deletar_ouvidoria(cliente_id: int, item_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("DELETE FROM ouvidoria WHERE id=%s AND cliente_id=%s", (item_id, cliente_id))
        return {"status": "ok"}
    finally:
        db.close()

# ================= CHATBOT IA ÁRVORE =================
@app.get("/cliente/{cliente_id}/chatbot")
def get_chatbot(cliente_id: int):
    db = get_db()
    try:
        cursor = db.cursor(pymysql.cursors.DictCursor)
        cursor.execute("SELECT step_key, mensagem, botoes_json FROM chatbot_fluxos WHERE cliente_id = %s", (cliente_id,))
        return {"fluxo": cursor.fetchall()}
    finally:
        db.close()

@app.post("/cliente/{cliente_id}/chatbot/salvar_no")
async def salvar_chatbot_no(cliente_id: int, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    body = await request.json()
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("SELECT id FROM chatbot_fluxos WHERE cliente_id=%s AND step_key=%s", (cliente_id, body.get('step_key')))
        if cursor.fetchone():
            cursor.execute("UPDATE chatbot_fluxos SET mensagem=%s, botoes_json=%s WHERE cliente_id=%s AND step_key=%s", (body.get('mensagem'), body.get('botoes_json'), cliente_id, body.get('step_key')))
        else:
            cursor.execute("INSERT INTO chatbot_fluxos (cliente_id, step_key, mensagem, botoes_json) VALUES (%s, %s, %s, %s)", (cliente_id, body.get('step_key'), body.get('mensagem'), body.get('botoes_json')))
        return {"status": "ok"}
    finally:
        db.close()

@app.delete("/cliente/{cliente_id}/chatbot/deletar_no/{step_key}")
async def deletar_chatbot_no(cliente_id: int, step_key: str, request: Request, token: str = None):
    if not verificar_autorizacao(cliente_id, request, token): raise HTTPException(status_code=401)
    db = get_db()
    try:
        cursor = db.cursor()
        cursor.execute("DELETE FROM chatbot_fluxos WHERE step_key=%s AND cliente_id=%s AND step_key != 'inicio'", (step_key, cliente_id))
        return {"status": "ok"}
    finally:
        db.close()

@app.get("/")
def render_master(): return FileResponse("index.html")

@app.get("/cliente/index.html")
def render_cliente(): return FileResponse("cliente/index.html")

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=API_PORT)