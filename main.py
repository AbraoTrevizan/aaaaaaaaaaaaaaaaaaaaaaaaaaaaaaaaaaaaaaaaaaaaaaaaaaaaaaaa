from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
import pymysql
import pymysql.cursors
import secrets
import uvicorn

app = FastAPI()
API_PORT = 8002

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

def get_db():
    return pymysql.connect(host="127.0.0.1", port=3306, user="root", password="", database="tsii_saas_master")


def ensure_schema():
    try:
        conn = pymysql.connect(host="127.0.0.1", port=3306, user="root", password="")
        cursor = conn.cursor()
        cursor.execute("CREATE DATABASE IF NOT EXISTS tsii_saas_master")
        cursor.execute("USE tsii_saas_master")

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS clientes (
            id INT AUTO_INCREMENT PRIMARY KEY,
            nome VARCHAR(255) NOT NULL,
            dominio VARCHAR(255) NOT NULL,
            slogan TEXT,
            texto_sobre TEXT,
            telefone VARCHAR(100),
            whatsapp VARCHAR(255),
            pdf_url VARCHAR(255),
            pdf_nome VARCHAR(255),
            tema VARCHAR(50) DEFAULT 'tema-moderno',
            admin_token VARCHAR(255),
            hero_imagem_url VARCHAR(500),
            carrossel_1 VARCHAR(255),
            carrossel_2 VARCHAR(255),
            carrossel_3 VARCHAR(255),
            chatbot_boas_vindas TEXT DEFAULT 'Olá! Como posso ajudar?',
            chatbot_ativo INT DEFAULT 1,
            painel_adm_ativo INT DEFAULT 0,
            painel_adm_senha VARCHAR(255),
            logo_url VARCHAR(500),
            cor_primaria VARCHAR(50) DEFAULT '#0f172a',
            cor_secundaria VARCHAR(50) DEFAULT '#38bdf8',
            layout_order TEXT DEFAULT '["sobre","portfolio","mod_noticias","mod_transparencia","mod_trabalhe_conosco","mod_ouvidoria","mod_nps","mod_intranet","contato"]'
        )""")
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS modulos (
            id INT AUTO_INCREMENT PRIMARY KEY,
            nome_exibicao VARCHAR(255) NOT NULL,
            chave_tecnica VARCHAR(100) NOT NULL UNIQUE
        )""")
        modulos = [
            ('Módulo de Notícias & Blog', 'mod_noticias'), ('Portal da Transparência', 'mod_transparencia'),
            ('Assistente Virtual (Chatbot IA)', 'mod_chatbot'), ('Botão Flutuante do WhatsApp', 'mod_whatsapp'),
            ('Trabalhe Conosco (RH)', 'mod_trabalhe_conosco'), ('Ouvidoria Segura (LGPD)', 'mod_ouvidoria'),
            ('NPS de Atendimento (Avaliação)', 'mod_nps'), ('Intranet do Colaborador', 'mod_intranet')
        ]
        for nome, chave in modulos:
            cursor.execute("INSERT IGNORE INTO modulos (nome_exibicao, chave_tecnica) VALUES (%s, %s)", (nome, chave))
        cursor.execute("CREATE TABLE IF NOT EXISTS permissoes (id INT AUTO_INCREMENT PRIMARY KEY, cliente_id INT NOT NULL, modulo_id INT NOT NULL, status_ativo INT DEFAULT 1)")
        cursor.execute("CREATE TABLE IF NOT EXISTS noticias (id INT AUTO_INCREMENT PRIMARY KEY, cliente_id INT NOT NULL, titulo VARCHAR(255) NOT NULL, conteudo TEXT NOT NULL)")
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS chatbot_respostas (
            id INT AUTO_INCREMENT PRIMARY KEY,
            cliente_id INT NOT NULL,
            pergunta VARCHAR(255) NOT NULL,
            resposta TEXT NOT NULL,
            ativa INT DEFAULT 1
        )""")

        cursor.execute("SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA='tsii_saas_master' AND TABLE_NAME='clientes'")
        colunas = {row[0] for row in cursor.fetchall()}
        campos_extras = {
            'hero_imagem_url': 'VARCHAR(500)',
            'carrossel_1': 'VARCHAR(255)',
            'carrossel_2': 'VARCHAR(255)',
            'carrossel_3': 'VARCHAR(255)',
            'chatbot_boas_vindas': "TEXT DEFAULT 'Olá! Como posso ajudar?'",
            'chatbot_ativo': 'INT DEFAULT 1',
            'painel_adm_ativo': 'INT DEFAULT 0',
            'painel_adm_senha': 'VARCHAR(255)',
            'logo_url': 'VARCHAR(500)',
            'cor_primaria': "VARCHAR(50) DEFAULT '#0f172a'",
            'cor_secundaria': "VARCHAR(50) DEFAULT '#38bdf8'",
            'layout_order': "TEXT DEFAULT '[\"sobre\",\"portfolio\",\"mod_noticias\",\"mod_transparencia\",\"mod_trabalhe_conosco\",\"mod_ouvidoria\",\"mod_nps\",\"mod_intranet\",\"contato\"]'",

        }
        for nome_campo, tipo in campos_extras.items():
            if nome_campo not in colunas:
                cursor.execute(f"ALTER TABLE clientes ADD COLUMN {nome_campo} {tipo}")

        conn.commit()
        conn.close()
        print("✅ Banco pronto!")
    except Exception as e:
        print("Erro no setup:", e)


ensure_schema()

@app.get("/clientes")
def listar_clientes():
    try:
        db = get_db()
        cursor = db.cursor(pymysql.cursors.DictCursor)
        cursor.execute("SELECT * FROM clientes")
        res = cursor.fetchall()
        db.close()
        return res
    except Exception as e:
        print("Erro em /clientes:", e)
        return []

@app.post("/clientes")
async def criar_cliente(request: Request):
    try:
        body = await request.json()
        print("📥 Dados recebidos para cadastro:", body)
        nome = body.get("nome")
        dominio = body.get("dominio")
        
        if not nome or not dominio:
            return {"status": "erro", "detalhe": "Nome ou domínio vazios"}

        db = get_db()
        cursor = db.cursor()
        cursor.execute("INSERT INTO clientes (nome, dominio) VALUES (%s, %s)", (nome, dominio))
        db.commit()
        db.close()
        print("✅ Cliente cadastrado com sucesso no banco!")
        return {"status": "criado"}
    except Exception as e:
        print("❌ Erro ao inserir cliente:", e)
        return {"status": "erro", "detalhe": str(e)}

@app.delete("/clientes/{cliente_id}")
def deletar_cliente(cliente_id: int):
    db = get_db()
    cursor = db.cursor()
    cursor.execute("DELETE FROM clientes WHERE id = %s", (cliente_id,))
    db.commit()
    db.close()
    return {"status": "deletado"}

@app.get("/cliente/{cliente_id}/permissoes")
def get_permissoes(cliente_id: int):
    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)
    cursor.execute("SELECT id as modulo_id, nome_exibicao, chave_tecnica FROM modulos")
    modulos = cursor.fetchall()
    cursor.execute("SELECT modulo_id, status_ativo FROM permissoes WHERE cliente_id = %s", (cliente_id,))
    perm = {p['modulo_id']: p['status_ativo'] for p in cursor.fetchall()}
    for m in modulos:
        m['status_ativo'] = perm.get(m['modulo_id'], 0)
    db.close()
    return {"modulos_liberados": modulos}

@app.put("/cliente/{cliente_id}/permissoes")
def update_permissao(cliente_id: int, mod: dict):
    db = get_db()
    cursor = db.cursor()
    cursor.execute("SELECT id FROM permissoes WHERE cliente_id=%s AND modulo_id=%s", (cliente_id, mod.get('modulo_id')))
    if cursor.fetchone():
        cursor.execute("UPDATE permissoes SET status_ativo=%s WHERE cliente_id=%s AND modulo_id=%s", (mod.get('status_ativo'), cliente_id, mod.get('modulo_id')))
    else:
        cursor.execute("INSERT INTO permissoes (cliente_id, modulo_id, status_ativo) VALUES (%s, %s, %s)", (cliente_id, mod.get('modulo_id'), mod.get('status_ativo')))
    db.commit()
    db.close()
    return {"status": "ok"}

@app.get("/cliente/{cliente_id}/config-site")
def get_site(cliente_id: int, token: str = None):
    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)
    cursor.execute("SELECT * FROM clientes WHERE id = %s", (cliente_id,))
    res = cursor.fetchone()
    db.close()
    if res:
        res['nome_empresa'] = res.get('nome') or ''
        res['admin_autorizado'] = bool(token and res.get('admin_token') == token)
        return res
    return {}


@app.put("/cliente/{cliente_id}/config-site")
def save_site(cliente_id: int, config: dict):
    db = get_db()
    cursor = db.cursor()
    cursor.execute("""
        UPDATE clientes SET nome=%s, slogan=%s, texto_sobre=%s, telefone=%s,
        whatsapp=%s, pdf_url=%s, pdf_nome=%s, tema=%s,
        hero_imagem_url=%s, carrossel_1=%s, carrossel_2=%s, carrossel_3=%s,
        chatbot_boas_vindas=%s, chatbot_ativo=%s,
        painel_adm_ativo=%s, painel_adm_senha=%s,
        logo_url=%s, cor_primaria=%s, cor_secundaria=%s,
        layout_order=%s WHERE id=%s
    """, (
        config.get('nome_empresa'),
        config.get('slogan'),
        config.get('texto_sobre'),
        config.get('telefone'),
        config.get('whatsapp'),
        config.get('pdf_url'),
        config.get('pdf_nome'),
        config.get('tema') or 'tema-moderno',
        config.get('hero_imagem_url'),
        config.get('carrossel_1'),
        config.get('carrossel_2'),
        config.get('carrossel_3'),
        config.get('chatbot_boas_vindas') or 'Olá! Como posso ajudar?',
        1 if config.get('chatbot_ativo') in (True, 1, 'true', 'True') else 0,
        1 if config.get('painel_adm_ativo') in (True, 1, 'true', 'True') else 0,
        config.get('painel_adm_senha') or None,
        config.get('logo_url') or None,
        config.get('cor_primaria') or '#0f172a',
        config.get('cor_secundaria') or '#38bdf8',
        config.get('layout_order') or '["sobre","portfolio","mod_noticias","mod_transparencia","mod_trabalhe_conosco","mod_ouvidoria","mod_nps","mod_intranet","contato"]',
        cliente_id,
    ))
    db.commit()
    db.close()
    return {"status": "ok"}


@app.get("/cliente/{cliente_id}/noticias")
def listar_noticias(cliente_id: int):
    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)
    cursor.execute("SELECT * FROM noticias WHERE cliente_id = %s ORDER BY id DESC", (cliente_id,))
    res = cursor.fetchall()
    db.close()
    return res


@app.post("/cliente/{cliente_id}/noticias")
async def criar_noticia(cliente_id: int, request: Request):
    body = await request.json()
    titulo = (body or {}).get('titulo', '').strip()
    conteudo = (body or {}).get('conteudo', '').strip()
    if not titulo or not conteudo:
        return {"status": "erro", "detalhe": "Título e conteúdo obrigatórios"}

    db = get_db()
    cursor = db.cursor()
    cursor.execute("INSERT INTO noticias (cliente_id, titulo, conteudo) VALUES (%s, %s, %s)", (cliente_id, titulo, conteudo))
    db.commit()
    db.close()
    return {"status": "criado"}


@app.get("/cliente/{cliente_id}/chatbot")
def get_chatbot(cliente_id: int):
    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)
    cursor.execute("SELECT chatbot_boas_vindas, chatbot_ativo FROM clientes WHERE id = %s", (cliente_id,))
    cliente = cursor.fetchone() or {}
    cursor.execute("SELECT * FROM chatbot_respostas WHERE cliente_id = %s AND ativa = 1 ORDER BY id DESC", (cliente_id,))
    respostas = cursor.fetchall()
    db.close()
    return {
        "ativo": bool(cliente.get('chatbot_ativo') == 1),
        "boas_vindas": cliente.get('chatbot_boas_vindas') or 'Olá! Como posso ajudar?',
        "respostas": respostas,
    }


@app.post("/cliente/{cliente_id}/chatbot")
async def criar_chatbot(cliente_id: int, request: Request):
    body = await request.json()
    pergunta = (body or {}).get('pergunta', '').strip()
    resposta = (body or {}).get('resposta', '').strip()

    if pergunta and not resposta:
        db = get_db()
        cursor = db.cursor(pymysql.cursors.DictCursor)
        cursor.execute("SELECT pergunta, resposta FROM chatbot_respostas WHERE cliente_id=%s AND ativa=1 ORDER BY id DESC", (cliente_id,))
        respostas = cursor.fetchall()
        db.close()

        match = None
        p_lower = pergunta.lower()
        for item in respostas:
            if (item.get('pergunta') or '').lower() in p_lower or p_lower in (item.get('pergunta') or '').lower():
                match = item.get('resposta')
                break

        return {"resposta": match or "Olá! Posso ajudar com informações sobre o escritório. Envie sua dúvida e em breve responderemos."}

    if not pergunta or not resposta:
        return {"status": "erro", "detalhe": "Pergunta e resposta obrigatórias"}

    db = get_db()
    cursor = db.cursor()
    cursor.execute("INSERT INTO chatbot_respostas (cliente_id, pergunta, resposta, ativa) VALUES (%s, %s, %s, 1)", (cliente_id, pergunta, resposta))
    db.commit()
    db.close()
    return {"status": "criado"}


@app.post("/cliente/{cliente_id}/login-admin")
async def login_admin(cliente_id: int, request: Request):
    body = await request.json()
    senha = (body or {}).get("senha", "").strip()
    if not senha:
        return {"ok": False, "detalhe": "Senha vazia"}

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)
    cursor.execute("SELECT painel_adm_senha, admin_token FROM clientes WHERE id = %s", (cliente_id,))
    cliente = cursor.fetchone() or {}
    senha_esperada = (cliente.get("painel_adm_senha") or "").strip()
    token = cliente.get("admin_token") or secrets.token_hex(16)

    if senha_esperada and senha == senha_esperada:
        if not cliente.get("admin_token"):
            cursor.execute("UPDATE clientes SET admin_token = %s WHERE id = %s", (token, cliente_id))
            db.commit()
        db.close()
        return {"ok": True, "token": token}

    db.close()
    return {"ok": False, "detalhe": "Senha incorreta"}


@app.post("/cliente/{cliente_id}/gerar-token-admin")
def gerar_token_admin(cliente_id: int):
    token = secrets.token_hex(16)
    db = get_db()
    cursor = db.cursor()
    cursor.execute("UPDATE clientes SET admin_token = %s WHERE id = %s", (token, cliente_id))
    db.commit()
    db.close()
    return {"token": token}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=API_PORT)