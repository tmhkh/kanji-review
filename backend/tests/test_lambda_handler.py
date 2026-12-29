from types import SimpleNamespace

from app.lambda_handler import handler


def test_API_Gatewayの要求を処理する() -> None:
    event = {
        "version": "2.0",
        "routeKey": "ANY /api/{proxy+}",
        "rawPath": "/api/health",
        "rawQueryString": "",
        "headers": {"host": "example.com"},
        "requestContext": {
            "http": {"method": "GET", "path": "/api/health", "protocol": "HTTP/1.1", "sourceIp": "192.0.2.1"},
            "stage": "$default",
        },
        "isBase64Encoded": False,
    }
    response = handler(event, SimpleNamespace())
    assert response["statusCode"] == 200 and response["body"] == '{"ok":true}'
