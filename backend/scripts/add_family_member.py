"""ログインできる人を家族に加える(管理者用)。

使い方(環境変数 DYNAMODB_TABLE にテーブル名を入れておく):
  python -m scripts.add_family_member --sub <Cognito の sub> --family <家族の名前>
父と母を同じ --family で登録すると、同じ子供のデータを使える。
"""

from __future__ import annotations

import argparse
import os

from app.store import DynamoStore, update


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sub", required=True)
    parser.add_argument("--family", required=True)
    args = parser.parse_args()
    store = DynamoStore(os.environ["DYNAMODB_TABLE"])
    update(store, f"USER#{args.sub}", "MEMBERSHIP", lambda old: {**(old or {}), "family_id": args.family})
    print("登録しました")


if __name__ == "__main__":
    main()
