#!/bin/sh
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
# No-Docker run path: local Worker + local D1 via wrangler.
set -e
cd "$(dirname "$0")"
npx wrangler d1 execute j1k-duke --local --command "CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT,email TEXT UNIQUE NOT NULL,name TEXT,salt TEXT NOT NULL,pass_hash TEXT NOT NULL,created_at TEXT NOT NULL);CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,token_hash TEXT UNIQUE NOT NULL,csrf TEXT NOT NULL,expires_at TEXT NOT NULL,created_at TEXT NOT NULL);CREATE TABLE IF NOT EXISTS records(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,title TEXT NOT NULL,input TEXT,result TEXT,created_at TEXT NOT NULL);CREATE TABLE IF NOT EXISTS audit_log(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER,action TEXT NOT NULL,detail TEXT,created_at TEXT NOT NULL);"
exec npx wrangler dev
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
