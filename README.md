# kanji-review

子供が間違えた漢字を記録し、復習プリントを作る、家族向けの Web アプリです。

## できること

- 子供ごとに、間違えた漢字・言葉を記録する(同じ言葉は間違えた回数が増えます)
- A4横・上下2段・20問・17mmマスの復習プリントと解答を作る
- Amazon Bedrock の Claude で、読みと例文の候補を作る(設定した場合だけ)
- 学年別漢字配当表(1,026字)で未習の漢字を確かめる
- 同じ家族として登録した人どうしで、データを共有する

まだないもの: 丸付けしたプリントの撮影と記録、復習時期の自動調整。
プリントには、撮影に備えて QR コード(プリントの番号だけ)と四隅の目印を入れてあります。

## 手元で動かす

Python 3.12 以上と Node.js 22 以上を使います。手元ではログインを省き、データを `backend/.local/` に保存します。

```powershell
# バックエンド
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
$env:APP_ENV = "local"
uvicorn app.main:app --reload

# フロントエンド(別のターミナル)
cd frontend
npm ci
npm run dev
```

<http://localhost:5180> を開きます。VS Code では「Full Stack」で両方を起動できます(`backend/.venv` を Python に選んでおきます)。

例文の自動作成を試すときは、AWS にログインしたうえで `BEDROCK_MODEL_ID` も設定します(`backend/.env.example` を参照)。
利用量に応じて料金がかかります。Bedrock に送るのは言葉と学年だけです。

## 確認

```powershell
cd backend; ruff check .; ruff format --check .; mypy; pytest --cov=app
cd frontend; npm run build
cd infra; npm run typecheck; npm test
```

## AWS へのデプロイ

[infra/README.md](infra/README.md) を参照してください。

## 印刷

倍率100%(「用紙に合わせる」は使わない)・余白なしで印刷します。縮小するとマスが17mmになりません。
書体は、端末にある教科書体(Windows の「UD デジタル 教科書体」など)を優先して使います。

## 公開リポジトリとしての注意

子供の名前、実際のプリントの写真、メールアドレス、AWS の ID、本番の URL はコミットしないでください。
設定は環境変数で渡します。

## 漢字データ

`backend/app/data/kanji.json` は [KANJIDIC2](https://www.edrdg.org/wiki/index.php/KANJIDIC_Project)
(Electronic Dictionary Research and Development Group)のデータを、
[kanji-data](https://github.com/davidluzgouveia/kanji-data) 経由で取り込み、学年を2020年度からの配当表に合わせて直したものです。
このファイルには [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/deed.ja) が適用されます。
