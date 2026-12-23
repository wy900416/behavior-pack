CREATE TABLE tasks (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open',
  idempotency_key TEXT UNIQUE
);
INSERT INTO tasks (id, title, status, idempotency_key) VALUES (5, 'late', 'open', 'u-5');
INSERT INTO tasks (id, title, status, idempotency_key) VALUES (2, 'early', 'open', 'u-2');
