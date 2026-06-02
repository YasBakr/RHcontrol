-- Patch: adicionar tipo_contrato em funcionarios
ALTER TABLE funcionarios
  ADD COLUMN tipo_contrato ENUM('clt','estagiario','aprendiz') NOT NULL DEFAULT 'clt'
  AFTER cargo;

-- Atualiza tolerância padrão para 10 minutos
UPDATE configuracoes SET valor='10' WHERE chave='tolerancia_minutos';
