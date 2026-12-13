import argparse
import os
from pathlib import Path
from uuid import uuid4

import jpype

from isolation_lab.journal import Journal
from isolation_lab.scenarios import ScenarioFailed, Tx, read_int

DERBY_VERSION = "10.17.1.0"
COUNT_SQL = (
    "SELECT COUNT(*) FROM item --DERBY-PROPERTIES index=CATEGORY_IDX\n"
    "WHERE category = 'book'"
)
INSERT_SQL = "INSERT INTO item VALUES (2, 'book')"


def start_jvm():
    if not jpype.isJVMStarted():
        jars = [os.environ.get(name) for name in ("DERBY_JAR", "DERBY_SHARED_JAR", "H2_JAR")]
        if not all(jars[:2]) or not all(Path(jar).is_file() for jar in jars if jar):
            raise FileNotFoundError("Set DERBY_JAR and DERBY_SHARED_JAR to the Derby jars")
        jpype.startJVM(classpath=[jar for jar in jars if jar], convertStrings=True)


def expect(actual, expected):
    if actual != expected:
        raise ScenarioFailed(f"expected {expected!r}, observed {actual!r}")


def run_scenario(journal, isolation):
    serializable = isolation == "SERIALIZABLE"
    name = "08_derby_no_phantom" if serializable else "07_derby_phantom"
    journal.begin(name)
    manager = jpype.JClass("java.sql.DriverManager")
    sql_error = jpype.JClass("java.sql.SQLException")
    url = f"jdbc:derby:memory:phantom_{uuid4().hex};create=true"
    setup = manager.getConnection(url)
    t1 = t2 = None
    try:
        version = str(setup.getMetaData().getDatabaseProductVersion())
        if not version.startswith(DERBY_VERSION):
            raise ScenarioFailed(f"expected Derby {DERBY_VERSION}, loaded {version}")
        journal.record("LAB", "engine", value=f"Apache Derby {version}")
        statement = setup.createStatement()
        try:
            for sql in (
                "CALL SYSCS_UTIL.SYSCS_SET_DATABASE_PROPERTY('derby.locks.waitTimeout', '1')",
                "CREATE TABLE item (id INT PRIMARY KEY, category VARCHAR(16) NOT NULL)",
                "ALTER TABLE item LOCKSIZE ROW",
                "CREATE INDEX category_idx ON item(category)",
                "INSERT INTO item VALUES (1, 'book')",
            ):
                statement.execute(sql)
                journal.record("LAB", "setup", sql=sql)
        finally:
            statement.close()

        t1 = Tx("T1", manager.getConnection(url), isolation, journal)
        t2 = Tx("T2", manager.getConnection(url), isolation, journal)
        t1.begin()
        t2.begin()
        first = t1.query_int("read count", COUNT_SQL)
        expect(first, 1)

        try:
            t2.execute("insert", INSERT_SQL)
        except sql_error as error:
            if not serializable or error.getSQLState() != "40XL1":
                raise
            t2.log("insert blocked", value=error.getSQLState())
            t2.rollback()
        else:
            if serializable:
                raise ScenarioFailed("SERIALIZABLE allowed an insert into the selected range")
            t2.commit()

        second = t1.query_int("read count again", COUNT_SQL)
        expect(second, 1 if serializable else 2)
        t1.commit()

        if serializable:
            # Retry in a new transaction after T1 releases its range lock.
            t2 = Tx("T2", t2.connection, isolation, journal)
            t2.begin()
            t2.execute("retry insert", INSERT_SQL)
            t2.commit()

        committed = read_int(setup, COUNT_SQL)
        expect(committed, 2)
        journal.record("LAB", "verify committed", sql=COUNT_SQL, value=committed)
        outcome = f"{'no phantom' if serializable else 'phantom observed'}: count {first} -> {second}"
        journal.record("LAB", "outcome", value=outcome, isolation=isolation)
        return outcome
    except Exception as error:
        journal.record("LAB", "error", value=f"{type(error).__name__}: {error}", isolation=isolation)
        raise
    finally:
        try:
            if t1 is not None:
                t1.close()
        finally:
            try:
                if t2 is not None:
                    t2.close()
            finally:
                setup.close()
                try:
                    manager.getConnection(url.replace(";create=true", ";drop=true"))
                except sql_error as error:
                    if error.getSQLState() != "08006":
                        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description="Phantom reads on Apache Derby")
    parser.add_argument("--journal", default="logs/derby.jsonl")
    args = parser.parse_args(argv)
    start_jvm()
    with Journal(args.journal) as journal:
        for isolation in ("REPEATABLE READ", "SERIALIZABLE"):
            print(f"PASS [{isolation}] {run_scenario(journal, isolation)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
