"""Dual-DB layer for JobRadar: MySQL 8.0 (PyMySQL) when configured via .env,
with automatic zero-setup SQLite fallback when running on a machine without .env.
Pure SQL only (no ORM).
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterator, Optional

import pymysql
from dotenv import load_dotenv
from pymysql.cursors import DictCursor


class DatabaseConnectionError(RuntimeError):
    """Raised when JobRadar cannot connect to the configured database."""


def _default_sqlite_path() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "data" / "jobradar.db"
    return Path("data") / "jobradar.db"


@dataclass(frozen=True)
class DBConfig:
    backend: str = "mysql"  # "mysql" | "sqlite"
    host: str = "127.0.0.1"
    port: int = 3306
    user: str = "root"
    password: str = ""
    database: str = "jobradar"
    sqlite_path: str = ""

    @property
    def display_label(self) -> str:
        if self.backend == "sqlite":
            return f"SQLite: {Path(self.sqlite_path or _default_sqlite_path()).name}"
        return f"MySQL: {self.database}"

    @classmethod
    def from_env(cls, env_path: Optional[str] = None) -> "DBConfig":
        env_found = False
        if env_path is not None:
            p = Path(env_path)
            env_found = p.exists()
            load_dotenv(dotenv_path=p if env_found else None, override=False)
        elif getattr(sys, "frozen", False):
            exe_env = Path(sys.executable).resolve().parent / ".env"
            env_found = exe_env.exists()
            if env_found:
                load_dotenv(dotenv_path=exe_env, override=False)
        else:
            cwd_env = Path(".env")
            env_found = cwd_env.exists()
            if env_found:
                load_dotenv(dotenv_path=cwd_env, override=False)

        explicit_backend = os.getenv("DB_BACKEND", "").strip().lower()
        has_mysql_env = bool(os.getenv("MYSQL_PASSWORD") or os.getenv("MYSQL_HOST"))

        if explicit_backend in ("mysql", "sqlite"):
            backend = explicit_backend
        elif env_found or has_mysql_env:
            backend = "mysql"
        else:
            backend = "sqlite"

        sqlite_path = os.getenv("SQLITE_PATH", "").strip() or str(_default_sqlite_path())
        return cls(
            backend=backend,
            host=os.getenv("MYSQL_HOST", "127.0.0.1").strip() or "127.0.0.1",
            port=int(os.getenv("MYSQL_PORT", "3306").strip() or "3306"),
            user=os.getenv("MYSQL_USER", "root").strip() or "root",
            password=os.getenv("MYSQL_PASSWORD", ""),
            database=os.getenv("MYSQL_DATABASE", "jobradar").strip() or "jobradar",
            sqlite_path=sqlite_path,
        )


SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS jobs (
        id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
        source VARCHAR(32) NOT NULL,
        sources_json JSON NOT NULL,
        dedup_key VARCHAR(255) NOT NULL,
        external_id VARCHAR(128) DEFAULT '',
        url VARCHAR(512) NOT NULL UNIQUE,
        title VARCHAR(255) NOT NULL,
        company VARCHAR(255) NOT NULL,
        role VARCHAR(64) NOT NULL,
        location_raw TEXT,
        is_hcmc TINYINT(1) NOT NULL DEFAULT 1,
        district VARCHAR(100) DEFAULT '',
        work_mode VARCHAR(64) DEFAULT '',
        level VARCHAR(64) DEFAULT '',
        experience_summary VARCHAR(64) DEFAULT '',
        salary_min INT NULL,
        salary_max INT NULL,
        salary_raw VARCHAR(128) DEFAULT '',
        posted_raw VARCHAR(64) DEFAULT '',
        description MEDIUMTEXT,
        requirements MEDIUMTEXT,
        skills_json JSON NOT NULL,
        first_seen_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        scanned_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        INDEX idx_jobs_filter (role, is_hcmc, work_mode, scanned_at),
        INDEX idx_jobs_dedup (dedup_key)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS job_source_links (
        id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
        job_id BIGINT UNSIGNED NOT NULL,
        source VARCHAR(32) NOT NULL,
        url VARCHAR(512) NOT NULL UNIQUE,
        first_seen_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        last_seen_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        INDEX idx_links_job_id (job_id),
        CONSTRAINT fk_links_job FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS applications (
        id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
        job_id BIGINT UNSIGNED NOT NULL UNIQUE,
        is_applied TINYINT(1) NOT NULL DEFAULT 0,
        applied_at DATETIME NULL,
        status VARCHAR(32) NOT NULL DEFAULT 'saved',
        notes TEXT,
        follow_up_date DATE NULL,
        updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        CONSTRAINT fk_app_job FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS application_history (
        id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
        application_id BIGINT UNSIGNED NOT NULL,
        old_status VARCHAR(32) DEFAULT '',
        new_status VARCHAR(32) NOT NULL,
        note TEXT,
        changed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        INDEX idx_hist_app_id (application_id),
        CONSTRAINT fk_hist_app FOREIGN KEY (application_id) REFERENCES applications(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS settings (
        setting_key VARCHAR(64) PRIMARY KEY,
        setting_value TEXT
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS scan_logs (
        id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
        started_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        finished_at DATETIME NULL,
        sources_json JSON NOT NULL,
        roles_json JSON NOT NULL,
        pages_scanned INT NOT NULL DEFAULT 0,
        total_found INT NOT NULL DEFAULT 0,
        total_new INT NOT NULL DEFAULT 0,
        status VARCHAR(32) NOT NULL DEFAULT 'running',
        error_message TEXT
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci
    """,
)

SQLITE_SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        source TEXT NOT NULL,
        sources_json TEXT NOT NULL,
        dedup_key TEXT NOT NULL,
        external_id TEXT DEFAULT '',
        url TEXT NOT NULL UNIQUE,
        title TEXT NOT NULL,
        company TEXT NOT NULL,
        role TEXT NOT NULL,
        location_raw TEXT DEFAULT '',
        is_hcmc INTEGER NOT NULL DEFAULT 1,
        district TEXT DEFAULT '',
        work_mode TEXT DEFAULT '',
        level TEXT DEFAULT '',
        experience_summary TEXT DEFAULT '',
        salary_min INTEGER NULL,
        salary_max INTEGER NULL,
        salary_raw TEXT DEFAULT '',
        posted_raw TEXT DEFAULT '',
        description TEXT DEFAULT '',
        requirements TEXT DEFAULT '',
        skills_json TEXT NOT NULL,
        first_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        scanned_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_jobs_filter ON jobs (role, is_hcmc, work_mode, scanned_at)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_dedup ON jobs (dedup_key)",
    """
    CREATE TABLE IF NOT EXISTS job_source_links (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_id INTEGER NOT NULL,
        source TEXT NOT NULL,
        url TEXT NOT NULL UNIQUE,
        first_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        last_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_links_job_id ON job_source_links (job_id)",
    """
    CREATE TABLE IF NOT EXISTS applications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_id INTEGER NOT NULL UNIQUE,
        is_applied INTEGER NOT NULL DEFAULT 0,
        applied_at TEXT NULL,
        status TEXT NOT NULL DEFAULT 'saved',
        notes TEXT DEFAULT '',
        follow_up_date TEXT NULL,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS application_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        application_id INTEGER NOT NULL,
        old_status TEXT DEFAULT '',
        new_status TEXT NOT NULL,
        note TEXT DEFAULT '',
        changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (application_id) REFERENCES applications(id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_hist_app_id ON application_history (application_id)",
    """
    CREATE TABLE IF NOT EXISTS settings (
        setting_key TEXT PRIMARY KEY,
        setting_value TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS scan_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        finished_at TEXT NULL,
        sources_json TEXT NOT NULL,
        roles_json TEXT NOT NULL,
        pages_scanned INTEGER NOT NULL DEFAULT 0,
        total_found INTEGER NOT NULL DEFAULT 0,
        total_new INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'running',
        error_message TEXT DEFAULT ''
    )
    """,
)


def _translate_sql_for_sqlite(sql: str, params: Any) -> tuple[str, list[Any]]:
    """Adapt standard PyMySQL %s queries cleanly for sqlite3."""
    s = sql
    s = re.sub(r"\bINSERT\s+IGNORE\s+INTO\b", "INSERT OR IGNORE INTO", s, flags=re.IGNORECASE)
    s = re.sub(
        r"ON\s+DUPLICATE\s+KEY\s+UPDATE\s+setting_value\s*=\s*VALUES\(setting_value\)",
        "ON CONFLICT(setting_key) DO UPDATE SET setting_value = excluded.setting_value",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"CAST\(j\.skills_json\s+AS\s+CHAR\)", "j.skills_json", s, flags=re.IGNORECASE)

    param_list: list[Any] = []
    if params is not None:
        raw_list = list(params) if isinstance(params, (list, tuple)) else [params]
        for v in raw_list:
            if isinstance(v, datetime):
                param_list.append(v.strftime("%Y-%m-%d %H:%M:%S"))
            else:
                param_list.append(v)

    # Convert JSON_CONTAINS(j.sources_json, %s) -> j.sources_json LIKE %s with wildcard
    if "JSON_CONTAINS(j.sources_json, %s)" in s:
        # Find the parameter index corresponding to JSON_CONTAINS
        prefix = s.split("JSON_CONTAINS(j.sources_json, %s)")[0]
        p_idx = prefix.count("%s")
        s = s.replace("JSON_CONTAINS(j.sources_json, %s)", "j.sources_json LIKE %s")
        if 0 <= p_idx < len(param_list):
            param_list[p_idx] = f"%{param_list[p_idx]}%"

    s = s.replace("%s", "?")
    return s, param_list


class _SQLiteCursorWrapper:
    def __init__(self, raw_cursor: sqlite3.Cursor) -> None:
        self._cur = raw_cursor

    @property
    def lastrowid(self) -> int:
        return int(self._cur.lastrowid or 0)

    def execute(self, sql: str, params: Any = None) -> "_SQLiteCursorWrapper":
        translated, clean_params = _translate_sql_for_sqlite(sql, params)
        if clean_params:
            self._cur.execute(translated, clean_params)
        else:
            self._cur.execute(translated)
        return self

    def fetchone(self) -> Optional[dict[str, Any]]:
        row = self._cur.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self._cur.fetchall()]

    def __enter__(self) -> "_SQLiteCursorWrapper":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self._cur.close()


class _SQLiteConnectionWrapper:
    def __init__(self, raw_conn: sqlite3.Connection) -> None:
        self._conn = raw_conn

    def cursor(self) -> _SQLiteCursorWrapper:
        return _SQLiteCursorWrapper(self._conn.cursor())

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()


def _decode_json_list(val: Any) -> list[str]:
    if val is None:
        return []
    if isinstance(val, list):
        return [str(x) for x in val]
    if isinstance(val, (bytes, bytearray)):
        val = val.decode("utf-8")
    if isinstance(val, str):
        try:
            parsed = json.loads(val)
            return [str(x) for x in parsed] if isinstance(parsed, list) else []
        except json.JSONDecodeError:
            return []
    return []


class JobRadarDB:
    """Pure-SQL Dual-DB repository (MySQL 8.0 when configured, SQLite zero-setup otherwise)."""

    def __init__(self, config: Optional[DBConfig] = None) -> None:
        self.config = config or DBConfig.from_env()

    def _connect(self, include_db: bool = True):
        if self.config.backend == "sqlite":
            db_path = Path(self.config.sqlite_path or _default_sqlite_path())
            db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(db_path), timeout=10)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            return _SQLiteConnectionWrapper(conn)

        kwargs: dict[str, Any] = {
            "host": self.config.host,
            "port": self.config.port,
            "user": self.config.user,
            "password": self.config.password,
            "charset": "utf8mb4",
            "cursorclass": DictCursor,
            "autocommit": False,
            "connect_timeout": 8,
        }
        if include_db:
            kwargs["database"] = self.config.database
        try:
            return pymysql.connect(**kwargs)
        except pymysql.MySQLError as exc:
            raise DatabaseConnectionError(
                f"Không thể kết nối MySQL ({self.config.host}:{self.config.port}, "
                f"db={self.config.database}, user={self.config.user}).\n"
                f"Vui lòng kiểm tra MySQL80 service đang chạy và file .env đã điền đúng mật khẩu "
                f"(hoặc xóa file .env để dùng SQLite cục bộ không cần cài MySQL).\n"
                f"Chi tiết: {exc}"
            ) from exc

    @contextmanager
    def connection(self, include_db: bool = True) -> Iterator[Any]:
        conn = self._connect(include_db=include_db)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        """Create the database and all 6 tables for the active backend (MySQL or SQLite)."""
        if self.config.backend == "sqlite":
            with self.connection(include_db=True) as conn:
                with conn.cursor() as cur:
                    for stmt in SQLITE_SCHEMA_STATEMENTS:
                        cur.execute(stmt)
            return

        db_name = self.config.database.replace("`", "")
        with self.connection(include_db=False) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
                    f"CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                )

        with self.connection(include_db=True) as conn:
            with conn.cursor() as cur:
                for stmt in SCHEMA_STATEMENTS:
                    cur.execute(stmt)

    def get_known_urls(self, source: Optional[str] = None) -> set[str]:
        with self.connection() as conn:
            with conn.cursor() as cur:
                if source:
                    cur.execute("SELECT url FROM job_source_links WHERE source = %s", (source,))
                else:
                    cur.execute("SELECT url FROM job_source_links")
                return {row["url"] for row in cur.fetchall()}

    def touch_source_url(self, url: str) -> bool:
        now = datetime.now()
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT job_id FROM job_source_links WHERE url = %s LIMIT 1",
                    (url,),
                )
                row = cur.fetchone()
                if not row:
                    return False
                job_id = row["job_id"]
                cur.execute(
                    "UPDATE job_source_links SET last_seen_at = %s WHERE url = %s",
                    (now, url),
                )
                cur.execute(
                    "UPDATE jobs SET scanned_at = %s WHERE id = %s",
                    (now, job_id),
                )
                return True

    def upsert_job(self, job: dict[str, Any]) -> tuple[int, bool]:
        now = datetime.now()
        source = job["source"]
        url = job["url"]
        dedup_key = job["dedup_key"]
        skills_json = json.dumps(job.get("skills", []), ensure_ascii=False)

        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT job_id FROM job_source_links WHERE url = %s LIMIT 1", (url,))
                existing_link = cur.fetchone()
                if existing_link:
                    job_id = int(existing_link["job_id"])
                    cur.execute(
                        "UPDATE job_source_links SET last_seen_at = %s WHERE url = %s",
                        (now, url),
                    )
                    cur.execute("UPDATE jobs SET scanned_at = %s WHERE id = %s", (now, job_id))
                    return job_id, False

                cur.execute(
                    "SELECT id, sources_json, description, requirements, salary_min, salary_max, salary_raw "
                    "FROM jobs WHERE dedup_key = %s LIMIT 1",
                    (dedup_key,),
                )
                existing_job = cur.fetchone()
                if existing_job:
                    job_id = int(existing_job["id"])
                    sources = _decode_json_list(existing_job["sources_json"])
                    if source not in sources:
                        sources.append(source)

                    new_desc = job.get("description") or ""
                    old_desc = existing_job.get("description") or ""
                    best_desc = new_desc if len(new_desc) > len(old_desc) else old_desc

                    new_req = job.get("requirements") or ""
                    old_req = existing_job.get("requirements") or ""
                    best_req = new_req if len(new_req) > len(old_req) else old_req

                    best_sal_min = existing_job.get("salary_min") or job.get("salary_min")
                    best_sal_max = existing_job.get("salary_max") or job.get("salary_max")
                    best_sal_raw = (
                        job.get("salary_raw")
                        if (job.get("salary_min") or job.get("salary_max"))
                        and not (existing_job.get("salary_min") or existing_job.get("salary_max"))
                        else existing_job.get("salary_raw")
                    )

                    cur.execute(
                        """
                        UPDATE jobs
                        SET sources_json = %s,
                            description = %s,
                            requirements = %s,
                            salary_min = %s,
                            salary_max = %s,
                            salary_raw = %s,
                            scanned_at = %s
                        WHERE id = %s
                        """,
                        (
                            json.dumps(sources, ensure_ascii=False),
                            best_desc,
                            best_req,
                            best_sal_min,
                            best_sal_max,
                            best_sal_raw,
                            now,
                            job_id,
                        ),
                    )
                    cur.execute(
                        """
                        INSERT IGNORE INTO job_source_links (job_id, source, url, first_seen_at, last_seen_at)
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (job_id, source, url, now, now),
                    )
                    return job_id, False

                sources_json = json.dumps(job.get("sources") or [source], ensure_ascii=False)
                cur.execute(
                    """
                    INSERT INTO jobs (
                        source, sources_json, dedup_key, external_id, url,
                        title, company, role, location_raw, is_hcmc, district,
                        work_mode, level, experience_summary,
                        salary_min, salary_max, salary_raw, posted_raw,
                        description, requirements, skills_json,
                        first_seen_at, scanned_at
                    ) VALUES (
                        %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s,
                        %s, %s, %s,
                        %s, %s, %s, %s,
                        %s, %s, %s,
                        %s, %s
                    )
                    """,
                    (
                        source,
                        sources_json,
                        dedup_key,
                        job.get("external_id", ""),
                        url,
                        job.get("title", ""),
                        job.get("company", ""),
                        job.get("role", "Other"),
                        job.get("location_raw", ""),
                        int(job.get("is_hcmc", 1)),
                        job.get("district", ""),
                        job.get("work_mode", ""),
                        job.get("level", ""),
                        job.get("experience_summary", ""),
                        job.get("salary_min"),
                        job.get("salary_max"),
                        job.get("salary_raw", ""),
                        job.get("posted_raw", ""),
                        job.get("description", ""),
                        job.get("requirements", ""),
                        skills_json,
                        now,
                        now,
                    ),
                )
                job_id = int(cur.lastrowid)
                cur.execute(
                    """
                    INSERT INTO job_source_links (job_id, source, url, first_seen_at, last_seen_at)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (job_id, source, url, now, now),
                )
                return job_id, True

    def query_jobs(
        self,
        source: Optional[str] = None,
        role: Optional[str] = None,
        level: Optional[str] = None,
        work_mode: Optional[str] = None,
        skill_keyword: Optional[str] = None,
        applied_filter: Optional[str] = None,
        days: Optional[int] = None,
        hcmc_only: bool = True,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []

        if hcmc_only:
            clauses.append("j.is_hcmc = 1")
        if source and source != "Tất cả":
            clauses.append("(j.source = %s OR JSON_CONTAINS(j.sources_json, %s))")
            params.extend([source, json.dumps(source)])
        if role and role != "Tất cả":
            clauses.append("j.role = %s")
            params.append(role)
        if level and level != "Tất cả":
            clauses.append("j.level = %s")
            params.append(level)
        if work_mode and work_mode != "Tất cả":
            clauses.append("j.work_mode = %s")
            params.append(work_mode)
        if skill_keyword and skill_keyword.strip():
            kw = f"%{skill_keyword.strip()}%"
            clauses.append(
                "(j.title LIKE %s OR j.company LIKE %s OR CAST(j.skills_json AS CHAR) LIKE %s "
                "OR j.requirements LIKE %s)"
            )
            params.extend([kw, kw, kw, kw])
        if applied_filter == "applied":
            clauses.append("COALESCE(a.is_applied, 0) = 1")
        elif applied_filter == "not_applied":
            clauses.append("COALESCE(a.is_applied, 0) = 0")
        if days is not None and days > 0:
            cutoff = datetime.now() - timedelta(days=days)
            clauses.append("j.scanned_at >= %s")
            params.append(cutoff)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT
                j.*,
                COALESCE(a.is_applied, 0) AS is_applied,
                a.applied_at,
                COALESCE(a.status, 'saved') AS app_status,
                COALESCE(a.notes, '') AS app_notes,
                a.follow_up_date
            FROM jobs j
            LEFT JOIN applications a ON a.job_id = j.id
            {where_sql}
            ORDER BY j.scanned_at DESC, j.id DESC
        """

        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()

        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["skills"] = _decode_json_list(item.get("skills_json"))
            item["sources"] = _decode_json_list(item.get("sources_json"))
            item["location"] = item.get("location_raw", "")
            item["salary"] = item.get("salary_raw", "")
            item["posted"] = item.get("posted_raw", "")
            result.append(item)
        return result

    def get_job_links(self, job_id: int) -> list[dict[str, Any]]:
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT source, url, first_seen_at, last_seen_at "
                    "FROM job_source_links WHERE job_id = %s ORDER BY id ASC",
                    (job_id,),
                )
                return [dict(r) for r in cur.fetchall()]

    def get_setting(self, key: str, default: Optional[str] = None) -> Optional[str]:
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT setting_value FROM settings WHERE setting_key = %s", (key,))
                row = cur.fetchone()
                return row["setting_value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO settings (setting_key, setting_value)
                    VALUES (%s, %s)
                    ON DUPLICATE KEY UPDATE setting_value = VALUES(setting_value)
                    """,
                    (key, value),
                )

    def get_all_settings(self) -> dict[str, str]:
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT setting_key, setting_value FROM settings")
                return {r["setting_key"]: r["setting_value"] for r in cur.fetchall()}

    def create_scan_log(self, sources: list[str], roles: list[str]) -> int:
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO scan_logs (started_at, sources_json, roles_json, status)
                    VALUES (%s, %s, %s, 'running')
                    """,
                    (
                        datetime.now(),
                        json.dumps(sources, ensure_ascii=False),
                        json.dumps(roles, ensure_ascii=False),
                    ),
                )
                return int(cur.lastrowid)

    def finish_scan_log(
        self,
        log_id: int,
        pages_scanned: int,
        total_found: int,
        total_new: int,
        status: str = "completed",
        error_message: str = "",
    ) -> None:
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE scan_logs
                    SET finished_at = %s,
                        pages_scanned = %s,
                        total_found = %s,
                        total_new = %s,
                        status = %s,
                        error_message = %s
                    WHERE id = %s
                    """,
                    (datetime.now(), pages_scanned, total_found, total_new, status, error_message, log_id),
                )
