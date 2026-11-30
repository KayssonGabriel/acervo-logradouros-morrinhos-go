BEGIN IMMEDIATE;
ALTER TABLE nome_historico ADD COLUMN data_uso TEXT;
ALTER TABLE nome_historico ADD COLUMN tipo_fonte TEXT;
PRAGMA user_version = 6;
COMMIT;
