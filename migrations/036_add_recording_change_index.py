"""Store optional change data without widening recording queries."""


def migrate(migrator, database, fake=False, **kwargs):
    migrator.sql(
        """CREATE TABLE recording_change_index (
            recording_id TEXT PRIMARY KEY NOT NULL,
            payload BLOB NOT NULL
        )"""
    )
    # Not every recording deletion runs on a connection with foreign_keys enabled.
    migrator.sql(
        """CREATE TRIGGER delete_recording_change_index AFTER DELETE ON recordings
        BEGIN
            DELETE FROM recording_change_index WHERE recording_id = OLD.id;
        END"""
    )


def rollback(migrator, database, fake=False, **kwargs):
    migrator.sql("DROP TRIGGER IF EXISTS delete_recording_change_index")
    migrator.sql("DROP TABLE IF EXISTS recording_change_index")
