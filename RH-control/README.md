# SmartPonto — Sistema de Gestão de Jornada

## Estrutura
```
RH-control/
├── banco/
│   └── schema.sql              ← DDL + dados iniciais
├── static/
│   ├── css/sp-theme.css        ← CSS compartilhado (paleta café/verde)
│   ├── js/api.js               ← JS compartilhado (SP.api, toast, etc.)
│   ├── fotos/                  ← Fotos dos funcionários (geradas pelo cadastro)
│   ├── anexos/                 ← Anexos de justificativas
│   ├── holerites/              ← PDFs gerados
│   └── planilhas/              ← XLSXs gerados
├── templates/
│   ├── login_rh.html
│   ├── login_funcionario.html
│   ├── dashboard_rh.html
│   └── portal_funcionario.html
├── utils/
│   ├── gerar_holerite.py       ← PDF holerite (ReportLab) + cálculo CLT
│   └── gerar_planilha.py       ← XLSX ponto (openpyxl)
├── ponto.py                    ← Totem desktop (tkinter + face_recognition)
├── app.py                      ← Backend Flask
└── requirements.txt
```

---

## 1. Pré-requisitos

- Python 3.10+
- MySQL 8.0+
- `cmake` e `dlib` (para `face-recognition`):
  ```bash
  # Ubuntu/Debian
  sudo apt install cmake libopenblas-dev liblapack-dev
  # Windows: instale cmake via https://cmake.org e Visual Studio Build Tools
  ```

---

## 2. Banco de dados

```bash
mysql -u root -p < banco/schema.sql
```

Usuário padrão: `admin@smartponto.com` / `admin123`

---

## 3. Instalação Python

```bash
python -m venv .venv
source .venv/bin/activate        # Linux/macOS
.venv\Scripts\activate           # Windows

pip install -r requirements.txt
```

---

## 4. Variáveis de ambiente (opcional)

| Variável      | Padrão        | Descrição             |
|---------------|---------------|-----------------------|
| DB_HOST       | 127.0.0.1     | Host MySQL            |
| DB_PORT       | 3306          | Porta MySQL           |
| DB_USER       | root          | Usuário MySQL         |
| DB_PASS       | (vazio)       | Senha MySQL           |
| DB_NAME       | smartponto    | Banco de dados        |
| SECRET_KEY    | (interno)     | Chave Flask           |
| JWT_SECRET    | (interno)     | Chave JWT             |
| MAIL_SMTP     | smtp.gmail.com| Servidor SMTP         |
| MAIL_PORT     | 587           | Porta SMTP            |
| MAIL_USER     | (vazio)       | E-mail remetente      |
| MAIL_PASS     | (vazio)       | Senha e-mail          |

---

## 5. Executar o servidor

```bash
python app.py
# Acesse: http://127.0.0.1:8080
```

---

## 6. Totem de ponto (ponto.py)

```bash
# Executar diretamente
python ponto.py

# Gerar .exe (Windows)
pip install pyinstaller
pyinstaller --onefile --windowed --name SmartPonto ponto.py
# Exe gerado em dist/SmartPonto.exe
# Copie para a pasta do servidor (precisa de acesso a static/fotos/)
```

### Cadastro facial
1. No Dashboard RH → aba **Funcionários** → editar funcionário → aba **Foto/Rosto**
2. Envie 3–4 fotos com boa iluminação, diferentes ângulos
3. As fotos são salvas em `static/fotos/{id}_{n}.jpg`
4. O `ponto.py` lê automaticamente ao iniciar

---

## 7. Acesso

| URL                          | Descrição              |
|------------------------------|------------------------|
| http://127.0.0.1:8080/       | Login RH               |
| http://127.0.0.1:8080/login-funcionario | Login Funcionário |
| http://127.0.0.1:8080/dashboard-rh | Painel RH        |
| http://127.0.0.1:8080/portal-funcionario | Portal Func.  |

---

## 8. Senha padrão do funcionário

Ao cadastrar um funcionário sem definir senha, a senha padrão é o **CPF somente dígitos**.
Ex.: CPF `123.456.789-00` → senha `12345678900`

Para alterar, edite o funcionário no Dashboard RH → aba **Contrato & Turno** → campo **Senha de Acesso**.

---

## 9. Agendador automático

O `app.py` executa tarefas automáticas via APScheduler:

- **Dia 30 de cada mês, 08h00** → Gera planilha XLSX + holerite PDF e envia por e-mail para cada funcionário
- **A cada 4 horas** → Verifica funcionários próximos do limite de horas extras e envia alerta

Configure o servidor SMTP em **Dashboard RH → Configurações**.
