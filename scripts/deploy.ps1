# 手元からデプロイする。通常は GitHub Actions(deploy.yml)を使う。
# 使い方: scripts/deploy.ps1 -Profile cdk-deploy        変更の確認だけなら -DiffOnly を付ける
param(
    [Parameter(Mandatory)][string]$Profile,
    [switch]$DiffOnly
)
$ErrorActionPreference = "Stop"
$root = Join-Path $PSScriptRoot ".."

function Invoke-Checked([scriptblock]$Command, [string]$Message) {
    & $Command
    if ($LASTEXITCODE -ne 0) { throw $Message }
}

# 環境に固有の値は SSM から読み、このプロセスの環境変数にだけ入れる(画面には出さない)
$json = aws ssm get-parameters-by-path --path /kanji-review/deploy --with-decryption `
    --region ap-northeast-1 --profile $Profile --output json
if ($LASTEXITCODE -ne 0) { throw "SSM の設定を読めませんでした" }
foreach ($parameter in ($json | Out-String | ConvertFrom-Json).Parameters) {
    [Environment]::SetEnvironmentVariable(($parameter.Name -split "/")[-1], $parameter.Value)
}
foreach ($name in "DOMAIN_NAME", "HOSTED_ZONE_ID", "CERTIFICATE_ARN", "COGNITO_USER_POOL_ID", "COGNITO_CLIENT_ID", "COGNITO_DOMAIN_URL") {
    if (-not [Environment]::GetEnvironmentVariable($name)) { throw "SSM に /kanji-review/deploy/$name がありません" }
}
$env:VITE_COGNITO_DOMAIN = $env:COGNITO_DOMAIN_URL
$env:VITE_COGNITO_CLIENT_ID = $env:COGNITO_CLIENT_ID

& (Join-Path $PSScriptRoot "build-lambda.ps1")

Push-Location (Join-Path $root "frontend")
try {
    Invoke-Checked { npm ci } "npm ci に失敗しました"
    Invoke-Checked { npm run build } "画面をビルドできませんでした"
}
finally { Pop-Location }

Push-Location (Join-Path $root "infra")
try {
    Invoke-Checked { npm ci } "npm ci に失敗しました"
    if ($DiffOnly) {
        Invoke-Checked { npx cdk diff --profile $Profile } "差分を確認できませんでした"
    }
    else {
        Invoke-Checked { npx cdk deploy --all --require-approval never --profile $Profile } "デプロイに失敗しました"
    }
}
finally { Pop-Location }
