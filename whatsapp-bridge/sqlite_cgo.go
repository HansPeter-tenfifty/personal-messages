//go:build !windows

package main

import _ "github.com/mattn/go-sqlite3"

const sqliteDriver = "sqlite3"
const sqliteForeignKeys = "_foreign_keys=on"
