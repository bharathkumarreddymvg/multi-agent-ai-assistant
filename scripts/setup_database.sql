-- Run as the postgres superuser (psql -U postgres -f scripts/setup_database.sql)
CREATE USER omnimind WITH PASSWORD 'CHANGE_ME';
CREATE DATABASE omnimind OWNER omnimind;
\c omnimind
CREATE EXTENSION IF NOT EXISTS vector;
