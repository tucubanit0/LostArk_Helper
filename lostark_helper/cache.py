"""Caché de traducciones en SQLite: un texto ya traducido no se vuelve a enviar.

Consultar es lo más frecuente (el modo pantalla hace ~60 consultas seguidas) y un
acierto no escribe en el disco: el contador de usos (`hits`) se acumula en
memoria y se vuelca con la siguiente escritura, cada HITS_EVERY s o al cerrar.
La base va en modo WAL con synchronous=NORMAL: cada commit es una escritura corta
al final del registro, sin esperar al disco (en Windows, con el antivirus, se nota).
"""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

from .textproc import cache_key


class TranslationCache:
    HITS_EVERY = 60.0     # s como mucho entre volcados de los contadores de uso
    HITS_MAX = 500        # o antes, si hay tantas claves pendientes

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._lock = threading.Lock()     # una conexión para los hilos del modo diálogo y del modo pantalla
        self._hits: dict[tuple[str, str], int] = {}
        self._hits_at = time.monotonic()
        self._closed = False
        try:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA synchronous=NORMAL")
        except sqlite3.DatabaseError:
            pass   # p. ej. una carpeta de red sin WAL: funciona igual en el modo clásico
        self._db.execute("""
            CREATE TABLE IF NOT EXISTS translations (
                key TEXT NOT NULL,
                target TEXT NOT NULL,
                source_text TEXT NOT NULL,
                translation TEXT NOT NULL,
                engine TEXT NOT NULL,
                reviewed INTEGER NOT NULL DEFAULT 0,   -- 1 = revisada por una persona
                created REAL NOT NULL,
                hits INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (key, target)
            )""")
        self._db.commit()

    def get(self, text: str, target: str) -> tuple[str, str, bool] | None:
        """(traducción, motor, revisada) o None."""
        key = cache_key(text)
        with self._lock:
            row = self._db.execute(
                "SELECT translation, engine, reviewed FROM translations WHERE key=? AND target=?",
                (key, target)).fetchone()
            if row:
                self._hits[(key, target)] = self._hits.get((key, target), 0) + 1
                if len(self._hits) >= self.HITS_MAX or time.monotonic() - self._hits_at >= self.HITS_EVERY:
                    self._flush_hits()
                    self._db.commit()
        return (row[0], row[1], bool(row[2])) if row else None

    def _flush_hits(self) -> None:
        """Vuelca los contadores pendientes (con el cerrojo tomado; el commit, aparte)."""
        if self._hits:
            self._db.executemany("UPDATE translations SET hits=hits+? WHERE key=? AND target=?",
                                 [(n, k, t) for (k, t), n in self._hits.items()])
            self._hits.clear()
        self._hits_at = time.monotonic()

    def put(self, text: str, target: str, translation: str, engine: str) -> None:
        with self._lock:
            self._flush_hits()   # de paso, en el mismo commit
            # No pisar traducciones revisadas a mano.
            self._db.execute("""
                INSERT INTO translations (key, target, source_text, translation, engine, created)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(key, target) DO UPDATE SET
                    translation=excluded.translation, engine=excluded.engine
                WHERE translations.reviewed = 0""",
                (cache_key(text), target, text, translation, engine, time.time()))
            self._db.commit()

    def rows(self, target: str, reviewed_only: bool = False):
        """(texto original, traducción, motor, revisada) para exportar a un paquete."""
        q = "SELECT source_text, translation, engine, reviewed FROM translations WHERE target=?"
        if reviewed_only:
            q += " AND reviewed=1"
        with self._lock:
            return self._db.execute(q + " ORDER BY created", (target,)).fetchall()

    def purge_terms(self, terms: list[str]) -> int:
        """Borra las traducciones automáticas (no revisadas) que contienen alguno de
        estos términos: tras cambiar el glosario hay que volver a traducirlas."""
        n = 0
        with self._lock:
            self._flush_hits()
            for t in terms:
                n += self._db.execute(
                    "DELETE FROM translations WHERE reviewed=0 AND instr(lower(source_text), ?) > 0",
                    (t.lower(),)).rowcount
            self._db.commit()
        return n

    def sync_glossary(self, glossary) -> int:
        """Si el glosario cambió desde la última vez (o no consta ninguna), purga lo
        afectado."""
        with self._lock:
            self._db.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
            row = self._db.execute("SELECT v FROM meta WHERE k='glossary'").fetchone()
        if row and row[0] == glossary.digest:
            return 0
        n = self.purge_terms([t.en for t in glossary.terms if t.es])
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO meta VALUES ('glossary', ?)", (glossary.digest,))
            self._db.commit()
        return n

    def close(self):
        """Vuelca los contadores pendientes y cierra (se puede llamar más de una vez)."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            try:
                self._flush_hits()
                self._db.commit()
            finally:
                self._db.close()
