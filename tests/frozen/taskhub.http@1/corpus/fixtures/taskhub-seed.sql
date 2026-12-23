CREATE TABLE tasks (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open',
  idempotency_key TEXT UNIQUE
);
INSERT INTO tasks (id, title, status, idempotency_key) VALUES (1, 'write spec', 'open', 'seed-1');
INSERT INTO tasks (id, title, status, idempotency_key) VALUES (2, 'ship release', 'done', 'seed-2');
