"""MySQL 8.0 database layer for JobRadar (pure PyMySQL + python-dotenv, NO ORM)."""

from __future__ import annotations

import json
import os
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
    """Raised when JobRadar cannot connect to the local MySQL 8.0 server."""


@dataclass(frozen=True)
class DBConfig:
    host: str = "127.0.0.1"
    port: int = 3306
    user: str = "root"
    password: str = ""
    database: str = "jobradar"

    @classmethod
    def from_env(cls, env_path: Optional[str] = None) -> "DBConfig":
        if env_path is not None:
            load_dotenv(dotenv_path=env_path, override=False)
        elif getattr(sys, "frozen", False):
            exe_env = Path(sys.executable).resolve().parent / ".env"
            load_dotenv(dotenv_path=exe_env if exe_env.exists() else None, override=False)
        else:
            load_dotenv(override=False)
        return cls(
            host=os.getenv("MYSQL_HOST", "127.0.0.1").strip() or "127.0.0.1",
            port=int(os.getenv("MYSQL_PORT", "3306").strip() or "3306"),
            user=os.getenv("MYSQL_USER", "root").strip() or "root",
            password=os.getenv("MYSQL_PASSWORD", ""),
            database=os.getenv("MYSQL_DATABASE", "jobradar").strip() or "jobradar",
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
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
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
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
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
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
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
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS settings (
        setting_key VARCHAR(64) PRIMARY KEY,
        setting_value TEXT
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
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
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
)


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
    """Pure-SQL MySQL 8.0 repository for JobRadar."""

    def __init__(self, config: Optional[DBConfig] = None) -> None:
        self.config = config or DBConfig.from_env()

    def _connect(self, include_db: bool = True):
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
                f"Vui lòng kiểm tra MySQL80 service đang chạy và file .env đã điền đúng mật khẩu.\n"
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
        """Create the database (utf8mb4) and all 6 InnoDB tables if they do not exist."""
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
        """Return all URLs already stored in job_source_links for fast duplicate skipping."""
        with self.connection() as conn:
            with conn.cursor() as cur:
                if source:
                    cur.execute("SELECT url FROM job_source_links WHERE source = %s", (source,))
                else:
                    cur.execute("SELECT url FROM job_source_links")
                return {row["url"] for row in cur.fetchall()}

    def touch_source_url(self, url: str) -> bool:
        """Update last_seen_at & scanned_at for an already-known URL without re-fetching details."""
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
        """Insert a new job or merge into an existing job by URL or cross-source dedup_key.

        Returns (job_id, is_new).
        """
        now = datetime.now()
        source = job["source"]
        url = job["url"]
        dedup_key = job["dedup_key"]
        skills_json = json.dumps(job.get("skills", []), ensure_ascii=False)

        with self.connection() as conn:
            with conn.cursor() as cur:
                # 1. Exact URL already exists in job_source_links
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

                # 2. Cross-source duplicate check via dedup_key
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

                    # Keep richer description / requirements / visible salary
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

                # 3. Brand new job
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
        applied_filter: Optional[str] = None,  # "all" | "applied" | "not_applied"
        days: Optional[int] = None,
        hcmc_only: bool = True,
    ) -> list[dict[str, Any]]:
        """Query jobs joined with application state using the 6 UI filters + time window."""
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
