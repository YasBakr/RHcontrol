-- ============================================================
--  SmartPonto — Schema MySQL (completo, sem patches)
-- ============================================================
CREATE DATABASE IF NOT EXISTS smartponto CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE smartponto;

-- ------------------------------------------------------------
-- Departamentos
-- ------------------------------------------------------------
CREATE TABLE departamentos (
    id          INT AUTO_INCREMENT PRIMARY KEY,
    nome        VARCHAR(100) NOT NULL,
    descricao   TEXT,
    ativo       TINYINT(1) DEFAULT 1,
    criado_em   DATETIME DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO departamentos (nome) VALUES
    ('Recursos Humanos'),('Tecnologia da Informação'),
    ('Financeiro'),('Comercial'),('Operações');

-- ------------------------------------------------------------
-- Turnos
-- ------------------------------------------------------------
CREATE TABLE turnos (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    nome            VARCHAR(80) NOT NULL,
    entrada         TIME NOT NULL,
    saida_almoco    TIME,
    retorno_almoco  TIME,
    saida           TIME NOT NULL,
    adicional_not   TINYINT(1) DEFAULT 0,
    ativo           TINYINT(1) DEFAULT 1
);

INSERT INTO turnos (nome, entrada, saida_almoco, retorno_almoco, saida, adicional_not) VALUES
    ('Comercial (08-17)',  '08:00', '12:00', '13:00', '17:00', 0),
    ('Manhã (06-14)',      '06:00', '10:00', '10:30', '14:00', 0),
    ('Tarde (14-22)',      '14:00', '18:00', '18:30', '22:00', 0),
    ('Noite (22-06)',      '22:00', '02:00', '02:30', '06:00', 1);

-- ------------------------------------------------------------
-- Benefícios
-- ------------------------------------------------------------
CREATE TABLE beneficios (
    id          INT AUTO_INCREMENT PRIMARY KEY,
    nome        VARCHAR(100) NOT NULL,
    descricao   TEXT,
    valor       DECIMAL(10,2) DEFAULT 0.00,
    ativo       TINYINT(1) DEFAULT 1
);

INSERT INTO beneficios (nome, valor) VALUES
    ('Vale Refeição',       660.00),
    ('Vale Alimentação',    440.00),
    ('Plano de Saúde',      320.00),
    ('Plano Odontológico',   80.00),
    ('Vale Transporte',     220.00),
    ('Seguro de Vida',       30.00);

-- ------------------------------------------------------------
-- Funcionários
-- ------------------------------------------------------------
CREATE TABLE funcionarios (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    nome            VARCHAR(150) NOT NULL,
    cpf             VARCHAR(14) UNIQUE NOT NULL,
    rg              VARCHAR(20),
    data_nasc       DATE,
    sexo            ENUM('M','F','O'),
    email           VARCHAR(150),
    telefone        VARCHAR(20),
    endereco        TEXT,
    cargo           VARCHAR(100),
    tipo_contrato   ENUM('clt','estagiario','aprendiz') NOT NULL DEFAULT 'clt',
    departamento_id INT,
    turno_id        INT,
    salario_base    DECIMAL(10,2) DEFAULT 0.00,
    data_admissao   DATE,
    data_demissao   DATE,
    foto_path       VARCHAR(255),
    ativo           TINYINT(1) DEFAULT 1,
    criado_em       DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (departamento_id) REFERENCES departamentos(id),
    FOREIGN KEY (turno_id)        REFERENCES turnos(id)
);

-- ------------------------------------------------------------
-- Senhas dos funcionários (portal web)
-- ------------------------------------------------------------
CREATE TABLE func_senhas (
    funcionario_id INT PRIMARY KEY,
    senha_hash     VARCHAR(255) NOT NULL,
    FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ------------------------------------------------------------
-- Contatos Familiares
-- ------------------------------------------------------------
CREATE TABLE contatos_familiares (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    funcionario_id  INT NOT NULL,
    nome            VARCHAR(150) NOT NULL,
    parentesco      VARCHAR(50),
    telefone        VARCHAR(20),
    FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
);

-- ------------------------------------------------------------
-- Funcionário × Benefícios
-- ------------------------------------------------------------
CREATE TABLE funcionario_beneficios (
    funcionario_id  INT NOT NULL,
    beneficio_id    INT NOT NULL,
    ativo           TINYINT(1) DEFAULT 1,
    PRIMARY KEY (funcionario_id, beneficio_id),
    FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE,
    FOREIGN KEY (beneficio_id)   REFERENCES beneficios(id)
);

-- ------------------------------------------------------------
-- Encodings Faciais
-- ------------------------------------------------------------
CREATE TABLE face_encodings (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    funcionario_id  INT NOT NULL,
    foto_path       VARCHAR(255) NOT NULL,
    encoding_blob   BLOB,
    criado_em       DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
);

-- ------------------------------------------------------------
-- Registros de Ponto
-- ------------------------------------------------------------
CREATE TABLE registros_ponto (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    funcionario_id  INT NOT NULL,
    data            DATE NOT NULL,
    tipo            ENUM('entrada','saida_almoco','retorno_almoco','saida') NOT NULL,
    hora            TIME NOT NULL,
    origem          ENUM('totem','manual','ajuste') DEFAULT 'totem',
    obs             TEXT,
    criado_em       DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id)
);

-- ------------------------------------------------------------
-- Justificativas
-- ------------------------------------------------------------
CREATE TABLE justificativas (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    funcionario_id  INT NOT NULL,
    data_ref        DATE NOT NULL,
    motivo          TEXT NOT NULL,
    anexo_path      VARCHAR(255),
    status          ENUM('pendente','aprovada','reprovada') DEFAULT 'pendente',
    obs_rh          TEXT,
    criado_em       DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id)
);

-- ------------------------------------------------------------
-- Solicitações
-- ------------------------------------------------------------
CREATE TABLE solicitacoes (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    funcionario_id  INT NOT NULL,
    tipo            ENUM('ferias','abono','adiantamento','outros') NOT NULL,
    descricao       TEXT,
    data_inicio     DATE,
    data_fim        DATE,
    status          ENUM('pendente','aprovada','reprovada') DEFAULT 'pendente',
    obs_rh          TEXT,
    criado_em       DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id)
);

-- ------------------------------------------------------------
-- Holerites
-- ------------------------------------------------------------
CREATE TABLE holerites (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    funcionario_id  INT NOT NULL,
    mes             TINYINT NOT NULL,
    ano             YEAR NOT NULL,
    salario_bruto   DECIMAL(10,2),
    total_descontos DECIMAL(10,2),
    salario_liquido DECIMAL(10,2),
    pdf_path        VARCHAR(255),
    gerado_em       DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id)
);

-- ------------------------------------------------------------
-- Notificações
-- ------------------------------------------------------------
CREATE TABLE notificacoes (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    funcionario_id  INT,
    titulo          VARCHAR(200) NOT NULL,
    mensagem        TEXT,
    lida            TINYINT(1) DEFAULT 0,
    criado_em       DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
);

-- ------------------------------------------------------------
-- Usuários RH
-- ------------------------------------------------------------
CREATE TABLE usuarios_rh (
    id          INT AUTO_INCREMENT PRIMARY KEY,
    nome        VARCHAR(150) NOT NULL,
    email       VARCHAR(150) UNIQUE NOT NULL,
    senha_hash  VARCHAR(255) NOT NULL,
    nivel       ENUM('admin','gestor','operador') DEFAULT 'operador',
    ativo       TINYINT(1) DEFAULT 1,
    criado_em   DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- admin / admin123
INSERT INTO usuarios_rh (nome, email, senha_hash, nivel) VALUES
    ('Administrador', 'admin@smartponto.com',
     '$2b$12$feBC40L6uOnz40Gqxx4GtO26L3ckrlTypRHWyY/spqM60IjHpvyxO', 'admin');

-- ------------------------------------------------------------
-- Configurações
-- ------------------------------------------------------------
CREATE TABLE configuracoes (
    chave   VARCHAR(100) PRIMARY KEY,
    valor   TEXT
);

INSERT INTO configuracoes (chave, valor) VALUES
    ('empresa_nome',        'Minha Empresa Ltda'),
    ('empresa_cnpj',        '00.000.000/0001-00'),
    ('empresa_endereco',    'Rua Exemplo, 123 — São Paulo/SP'),
    ('email_smtp',          'smtp.gmail.com'),
    ('email_porta',         '587'),
    ('email_usuario',       ''),
    ('email_senha',         ''),
    ('horas_extras_limite', '44'),
    ('tolerancia_minutos',  '10');
