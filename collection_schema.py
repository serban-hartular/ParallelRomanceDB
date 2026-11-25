"""Non-destructive schema-8 upgrade for etymon and independent plain rows."""

import re


CELL_VIEW = '''CREATE VIEW cell_records AS SELECT c.*, r.etimon_number,
    d.name AS "column", r.label, r.label_number, r.row_type_id,
    coalesce(t.is_etymon,0) AS is_etymon
    FROM cells c JOIN row_metadata r ON r.id=c.row_id
    JOIN column_definitions d ON d.id=c.column_id
    LEFT JOIN row_types t ON t.id=r.row_type_id'''


def upgrade(store):
    connection = store.connection
    # Also tolerate older tools restoring only a version marker on a database
    # whose tables already have the additive type metadata.
    if 'collection_type' in {r['name'] for r in connection.execute('PRAGMA table_info(dataset)')}:
        with store.transaction(write=True):
            connection.execute('UPDATE dataset SET schema_version=8')
        return
    # SQLite requires foreign_keys to be disabled before starting a table rebuild.
    # All DDL, copied data, checks, and the version marker commit together.
    connection.execute('PRAGMA foreign_keys=OFF')
    try:
        with store.transaction(write=True):
            connection.execute('DROP VIEW cell_records')
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'content_%'").fetchall():
                connection.execute('DROP TRIGGER "'+row[0]+'"')
            for table in ('column_definitions', 'dataset', 'trash', 'row_metadata', 'edit_history'):
                sql = connection.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()[0]
                sql = re.sub(r'CREATE TABLE\s+"?'+table+r'"?', 'CREATE TABLE '+table+'_new', sql, count=1)
                sql = sql.replace('etimon_number INTEGER NOT NULL', 'etimon_number INTEGER')
                sql = sql.replace('row_type_id INTEGER NOT NULL', 'row_type_id INTEGER')
                sql = sql.replace('initial_column_id INTEGER NOT NULL', 'initial_column_id INTEGER')
                sql = sql.replace('sheet_column>=2', 'sheet_column>=1')
                if table == 'column_definitions':
                    sql = sql.replace('id INTEGER PRIMARY KEY,', 'id INTEGER PRIMARY KEY AUTOINCREMENT,', 1)
                connection.execute(sql)
                connection.execute(f'INSERT INTO {table}_new SELECT * FROM {table}')
                connection.execute(f'DROP TABLE {table}')
                connection.execute(f'ALTER TABLE {table}_new RENAME TO {table}')
            connection.execute('ALTER TABLE column_definitions ADD COLUMN header_html TEXT')
            connection.execute("ALTER TABLE dataset ADD COLUMN collection_type TEXT NOT NULL DEFAULT 'etymon' CHECK(collection_type IN ('etymon','plain'))")
            connection.execute('ALTER TABLE dataset ADD COLUMN structure_revision INTEGER NOT NULL DEFAULT 0')
            connection.execute('CREATE INDEX row_trash ON row_metadata(trash_id)')
            store._history_indexes()
            connection.execute(CELL_VIEW)
            for table in ('cells', 'row_metadata', 'etymons', 'column_definitions', 'row_types'):
                for operation in ('INSERT', 'UPDATE', 'DELETE'):
                    connection.execute(f'''CREATE TRIGGER IF NOT EXISTS content_{table}_{operation.lower()}
                        AFTER {operation} ON {table} BEGIN
                        UPDATE dataset SET content_revision=content_revision+1; END''')
            connection.execute('''CREATE TRIGGER content_initial_column
                AFTER UPDATE OF initial_column_id ON dataset BEGIN
                UPDATE dataset SET content_revision=content_revision+1; END''')
            connection.execute('UPDATE dataset SET schema_version=8')
            violations = connection.execute('PRAGMA foreign_key_check').fetchall()
            if violations:
                raise ValueError('Collection upgrade failed its foreign-key check.')
    finally:
        connection.execute('PRAGMA foreign_keys=ON')
