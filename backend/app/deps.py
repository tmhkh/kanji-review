"""ログインの確認と、保存先の用意。"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .store import DynamoStore, LocalStore, Store

_bearer = HTTPBearer(auto_error=False)


def is_local() -> bool:
    if os.environ.get("APP_ENV") != "local":
        return False
    if os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
        # ログインなしの設定のまま公開しない
        raise RuntimeError("APP_ENV=local は AWS 上では使えません")
    return True


@lru_cache(maxsize=1)
def get_store() -> Store:
    if is_local():
        return LocalStore(Path(__file__).parent.parent / ".local" / "data.json")
    return DynamoStore(os.environ["DYNAMODB_TABLE"])


@lru_cache(maxsize=1)
def _jwks(issuer: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"{issuer}/.well-known/jwks.json", timeout=10)


def verify(token: str) -> str:
    """Cognito の ID トークンを確かめ、利用者の sub を返す。"""
    region = os.environ.get("COGNITO_REGION", "ap-northeast-1")
    pool_id = os.environ.get("COGNITO_USER_POOL_ID")
    client_id = os.environ.get("COGNITO_CLIENT_ID")
    if not pool_id or not client_id:
        raise HTTPException(503, "認証の設定がありません")
    issuer = f"https://cognito-idp.{region}.amazonaws.com/{pool_id}"
    try:
        key = _jwks(issuer).get_signing_key_from_jwt(token)
        claims: dict[str, Any] = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            audience=client_id,
            issuer=issuer,
            options={"require": ["exp", "aud", "iss", "sub"]},
        )
    except jwt.PyJWKClientConnectionError as exc:
        raise HTTPException(503, "認証基盤に接続できません") from exc
    except jwt.PyJWTError as exc:
        raise HTTPException(401, "ログインし直してください") from exc
    if claims.get("token_use") != "id":
        raise HTTPException(401, "ログインし直してください")
    return str(claims["sub"])


StoreDep = Annotated[Store, Depends(get_store)]


def get_family(
    store: StoreDep, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> str:
    """利用者の家族の PK を返す。家族に登録されていない人は使えない。"""
    if is_local():
        return "FAMILY#local"
    if credentials is None:
        raise HTTPException(401, "ログインしてください")
    membership = store.get(f"USER#{verify(credentials.credentials)}", "MEMBERSHIP")
    if membership is None:
        raise HTTPException(403, "このアプリを使う家族として登録されていません")
    return f"FAMILY#{membership['family_id']}"


FamilyDep = Annotated[str, Depends(get_family)]
