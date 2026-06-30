from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class DatabaseBackend(ABC):
    @abstractmethod
    def connect(self) -> None:
        ...

    @abstractmethod
    def close(self) -> None:
        ...

    @abstractmethod
    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        ...

    @abstractmethod
    def executemany(self, sql: str, params_seq: list[tuple[Any, ...]]) -> None:
        ...

    @abstractmethod
    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        ...

    @abstractmethod
    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        ...

    @abstractmethod
    def init_schema(self, schema_sql: str) -> None:
        ...

    @abstractmethod
    def begin(self) -> None:
        ...

    @abstractmethod
    def commit(self) -> None:
        ...

    @abstractmethod
    def rollback(self) -> None:
        ...
