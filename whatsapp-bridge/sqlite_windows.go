package main

import (
	"database/sql"

	"modernc.org/sqlite"
)

const sqliteDriver = "sqlite3"
const sqliteForeignKeys = "_pragma=foreign_keys(1)&_time_format=sqlite"

func init() {
	// whatsmeow uses the same name for the SQLite dialect and the SQL driver.
	sql.Register(sqliteDriver, &sqlite.Driver{})
}
