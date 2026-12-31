-- Creates the two local databases. Safe to run again: existing databases are kept.
-- Tables are created by Alembic, not here.
CREATE DATABASE IF NOT EXISTS marketmind
    CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;

-- Used only by automated tests, which wipe it on every run.
CREATE DATABASE IF NOT EXISTS marketmind_test
    CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;

-- The same, so that two halves of the tests can run at the same time.
CREATE DATABASE IF NOT EXISTS marketmind_test_2
    CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
