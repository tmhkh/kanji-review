# Lambda に載せるフォルダー(backend/.lambda_package)を作る。
$ErrorActionPreference = "Stop"
Push-Location (Join-Path $PSScriptRoot "../backend")
try {
    $package = ".lambda_package"
    if (Test-Path $package) { Remove-Item $package -Recurse -Force }
    python -m pip install --quiet --disable-pip-version-check -r requirements.txt -t $package `
        --platform manylinux2014_aarch64 --platform manylinux_2_28_aarch64 `
        --implementation cp --python-version 3.12 "--only-binary=:all:"
    if ($LASTEXITCODE -ne 0) { throw "依存パッケージを取得できませんでした" }
    Copy-Item app (Join-Path $package "app") -Recurse
    Get-ChildItem $package -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
    Write-Host "backend/.lambda_package を作りました"
}
finally {
    Pop-Location
}
