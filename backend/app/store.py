"""家族ごとのデータの保存。

DynamoDB の1つのテーブルに次の形で保存する。
  PK=FAMILY#<family_id>  SK=CHILD#<child_id>
  PK=FAMILY#<family_id>  SK=ENTRY#<child_id>#<entry_id>
  PK=FAMILY#<family_id>  SK=SHEET#<child_id>#<sheet_id>
  PK=USER#<sub>          SK=MEMBERSHIP            family_id=<family_id>

読み書きは必ず PK を通すので、ほかの家族のデータには届かない。
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

Item = dict[str, Any]


class ConflictError(Exception):
    """読んでから書くまでの間に、ほかの人が更新した。"""


class Store(Protocol):
    def get(self, pk: str, sk: str) -> Item | None: ...

    def query(self, pk: str, prefix: str) -> list[Item]: ...

    def put(self, pk: str, sk: str, item: Item) -> Item:
        """item の version が保存済みのものと同じときだけ書く。新規は version なし。"""
        ...

    def delete(self, pk: str, sk: str) -> None: ...


def update(
    store: Store, pk: str, sk: str, change: Callable[[Item | None], Item | None], attempts: int = 5
) -> Item | None:
    """読んで、変えて、書く。父と母が同時に更新しても、どちらの変更も失わない。None なら書かない。"""
    for _ in range(attempts):
        changed = change(store.get(pk, sk))
        if changed is None:
            return None
        try:
            return store.put(pk, sk, changed)
        except ConflictError:
            continue
    raise ConflictError


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


class DynamoStore:
    def __init__(self, table_name: str) -> None:
        self._table = boto3.resource("dynamodb").Table(table_name)

    @staticmethod
    def _item(raw: Item) -> Item:
        return {k: _plain(v) for k, v in raw.items() if k not in ("PK", "SK")}

    def get(self, pk: str, sk: str) -> Item | None:
        raw = self._table.get_item(Key={"PK": pk, "SK": sk}, ConsistentRead=True).get("Item")
        return self._item(raw) if raw else None

    def query(self, pk: str, prefix: str) -> list[Item]:
        args: dict[str, Any] = {
            "KeyConditionExpression": Key("PK").eq(pk) & Key("SK").begins_with(prefix),
            "ConsistentRead": True,
        }
        items: list[Item] = []
        while True:
            page = self._table.query(**args)
            items += [self._item(raw) for raw in page["Items"]]
            if "LastEvaluatedKey" not in page:
                return items
            args["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def put(self, pk: str, sk: str, item: Item) -> Item:
        version = item.get("version", 0)
        saved = {**item, "version": version + 1}
        args: dict[str, Any] = {"Item": {"PK": pk, "SK": sk, **saved}}
        if version:
            args["ConditionExpression"] = "version = :v"
            args["ExpressionAttributeValues"] = {":v": version}
        else:
            args["ConditionExpression"] = "attribute_not_exists(PK)"
        try:
            self._table.put_item(**args)
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise ConflictError from exc
            raise
        return saved

    def delete(self, pk: str, sk: str) -> None:
        self._table.delete_item(Key={"PK": pk, "SK": sk})


class LocalStore:
    """手元で試すための、JSON ファイルへの保存。path が None ならメモリーだけに置く。"""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._data: dict[str, dict[str, Item]] = {}
        if path and path.exists():
            self._data = json.loads(path.read_text(encoding="utf-8"))

    def _save(self) -> None:
        if self._path is None:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self._data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(temporary, self._path)

    def get(self, pk: str, sk: str) -> Item | None:
        with self._lock:
            item = self._data.get(pk, {}).get(sk)
            return dict(item) if item else None

    def query(self, pk: str, prefix: str) -> list[Item]:
        with self._lock:
            return [dict(v) for k, v in sorted(self._data.get(pk, {}).items()) if k.startswith(prefix)]

    def put(self, pk: str, sk: str, item: Item) -> Item:
        with self._lock:
            current = self._data.get(pk, {}).get(sk)
            version = item.get("version", 0)
            if (current["version"] if current else 0) != version:
                raise ConflictError
            saved = {**item, "version": version + 1}
            self._data.setdefault(pk, {})[sk] = saved
            self._save()
            return dict(saved)

    def delete(self, pk: str, sk: str) -> None:
        with self._lock:
            self._data.get(pk, {}).pop(sk, None)
            self._save()
