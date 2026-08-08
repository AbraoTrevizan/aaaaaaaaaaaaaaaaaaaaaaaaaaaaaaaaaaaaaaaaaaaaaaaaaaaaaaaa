const API_URL = 'http://127.0.0.1:8002';
let clienteSelecionadoId = null;

function mudarAba(id, el) {
    document.querySelectorAll('.main-content section').forEach(s => s.style.display = 'none');
    document.getElementById(id).style.display = 'block';
    document.querySelectorAll('.menu a').forEach(a => a.classList.remove('active'));
    el.classList.add('active');
}

async function carregarTabelaClientes() {
    try {
        const res = await fetch(`${API_URL}/clientes`);
        const data = await res.json();
        const tbody = document.querySelector('#tabela-clientes tbody');
        tbody.innerHTML = '';
        data.forEach(c => {
            tbody.innerHTML += `<tr><td>${c.id}</td><td>${c.nome}</td><td>${c.dominio}</td><td><button onclick="deletar(${c.id})" style="background:#ef4444;color:white;border:none;padding:6px 12px;border-radius:6px;cursor:pointer;">Excluir</button></td></tr>`;
        });
    } catch(e) {}
}

async function carregarClientesSeletor() {
    try {
        const res = await fetch(`${API_URL}/clientes`);
        const data = await res.json();
        const sel = document.getElementById('seletor-cliente');
        sel.innerHTML = '<option value="" disabled selected>Selecione...</option>';
        data.forEach(c => { sel.innerHTML += `<option value="${c.id}">${c.nome} (ID: ${c.id})</option>`; });
    } catch(e) {}
}

async function mudarClientePermissao() {
    clienteSelecionadoId = document.getElementById('seletor-cliente').value;
    if(!clienteSelecionadoId) return;

    document.getElementById('aviso-selecione-cliente').style.display = 'none';
    document.getElementById('painel-config-cliente').style.display = 'grid';

    try {
        const resConfig = await fetch(`${API_URL}/cliente/${clienteSelecionadoId}/config-site`);
        const config = await resConfig.json();
        document.getElementById('cfg-nome').value = config.nome_empresa || '';
        document.getElementById('cfg-slogan').value = config.slogan || '';
        document.getElementById('cfg-sobre').value = config.texto_sobre || '';
        document.getElementById('cfg-whatsapp').value = config.whatsapp || '';
        document.getElementById('cfg-pdf-url').value = config.pdf_url || '';
        document.getElementById('cfg-pdf-nome').value = config.pdf_nome || '';
    } catch(e) {}

    try {
        const res = await fetch(`${API_URL}/cliente/${clienteSelecionadoId}/permissoes`);
        const data = await res.json();
        const container = document.getElementById('lista-modulos');
        container.innerHTML = '';

        data.modulos_liberados.forEach(mod => {
            const checked = mod.status_ativo === 1 ? 'checked' : '';
            container.innerHTML += `
                <div style="background:#f8fafc; padding:15px; border-radius:8px; border:1px solid #cbd5e1; display:flex; justify-content:space-between; align-items:center;">
                    <div>
                        <h4 style="color:#0f172a; font-size:15px;">${mod.nome_exibicao}</h4>
                        <p style="color:#64748b; font-size:12px;">Chave: ${mod.chave_tecnica}</p>
                    </div>
                    <label class="switch">
                        <input type="checkbox" ${checked} onchange="toggleModulo(${mod.modulo_id}, this.checked)">
                        <span class="slider"></span>
                    </label>
                </div>
            `;
        });
    } catch(e) { console.error(e); }
}

async function salvarConfigMaster() {
    if(!clienteSelecionadoId) return;
    const payload = {
        nome_empresa: document.getElementById('cfg-nome').value,
        slogan: document.getElementById('cfg-slogan').value,
        texto_sobre: document.getElementById('cfg-sobre').value,
        telefone: "(15) 99999-9999",
        whatsapp: document.getElementById('cfg-whatsapp').value,
        instagram: "#", linkedin: "#",
        pdf_url: document.getElementById('cfg-pdf-url').value,
        pdf_nome: document.getElementById('cfg-pdf-nome').value,
        tema: "tema-moderno"
    };

    const res = await fetch(`${API_URL}/cliente/${clienteSelecionadoId}/config-site`, {
        method: 'PUT',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(payload)
    });

    if(res.ok) alert("Configurações salvas com sucesso!");
    else alert("Erro ao salvar.");
}

async function toggleModulo(moduloId, status) {
    if(!clienteSelecionadoId) return;
    await fetch(`${API_URL}/cliente/${clienteSelecionadoId}/permissoes`, {
        method: 'PUT',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ modulo_id: moduloId, status_ativo: status ? 1 : 0 })
    });
}

async function cadastrarCliente(e) {
    e.preventDefault();
    const nome = document.getElementById('nome-cliente').value;
    const dominio = document.getElementById('dominio-cliente').value;
    await fetch(`${API_URL}/clientes`, {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ nome, dominio })
    });
    document.getElementById('nome-cliente').value = '';
    document.getElementById('dominio-cliente').value = '';
    carregarTabelaClientes();
    carregarClientesSeletor();
}

async function deletar(id) {
    if(confirm("Deseja excluir?")) {
        await fetch(`${API_URL}/clientes/${id}`, { method: 'DELETE' });
        carregarTabelaClientes();
        carregarClientesSeletor();
    }
}

async function abrirPainelClienteSeguro() {
    const sel = document.getElementById('seletor-cliente');
    const id = sel.value;
    if(!id) { alert("Selecione um cliente!"); return; }
    const res = await fetch(`${API_URL}/cliente/${id}/gerar-token-admin`, { method: 'POST' });
    const data = await res.json();
    if(data.token) {
        window.open(`cliente/index.html?cliente_id=${id}&token=${data.token}`, '_blank');
    }
}