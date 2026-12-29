# AWS の構築とデプロイ

| スタック | リージョン | 内容 |
|---|---|---|
| `KanjiReviewApiStack` | ap-northeast-1 | DynamoDB、Lambda、API Gateway(Cognito のログインが必要) |
| `KanjiReviewWebStack` | us-east-1 | 画面(S3 + CloudFront)、WAF、CloudFront の無料プラン、DNS |
| `KanjiReviewDeployRoleStack` | ap-northeast-1 | GitHub Actions 用のロール(最初に1回だけ手動で作る) |

## 費用

- **CloudFront と WAF**: CloudFront の無料プラン(月100万リクエスト・100GB まで、WAF ルール5つまで)に入れます。
  無料プランは AWS アカウントに3つまでです。**すでに3つ使っている場合や、プランへの登録に失敗した場合は、
  WAF に固定費がかかります。** デプロイ後に、CloudFront の画面で無料プランになっていることを確かめてください。
- **Lambda、API Gateway、DynamoDB**: 使った分だけかかります。家族で使う量なら、ごくわずかです。
- **Bedrock**: 例文を作るたびにかかります。`BEDROCK_MODEL_ID` を設定しなければ使いません。

## はじめの準備(管理者が1回だけ)

1. 共通認証基盤に、このアプリの App Client を追加してデプロイする。
2. `ap-northeast-1` と `us-east-1` の両方で `npx cdk bootstrap` を済ませる。
3. 次の値を、SSM Parameter Store(ap-northeast-1)の `/kanji-review/deploy/<名前>` に入れる。

   | 名前 | 値 |
   |---|---|
   | `DOMAIN_NAME` | ベースのドメイン。画面は `kanji-review.<DOMAIN_NAME>` になる |
   | `HOSTED_ZONE_ID` | Route 53 のホストゾーン ID |
   | `CERTIFICATE_ARN` | us-east-1 のワイルドカード証明書の ARN |
   | `COGNITO_USER_POOL_ID` | 共通認証基盤の User Pool ID |
   | `COGNITO_CLIENT_ID` | 1で作った App Client の ID |
   | `COGNITO_DOMAIN_URL` | ログイン画面の URL(`https://` から。最後の `/` は付けない) |
   | `BEDROCK_MODEL_ID` | なくてもよい。例: `global.anthropic.claude-opus-5-6` |

   ```powershell
   aws ssm put-parameter --region ap-northeast-1 --type SecureString --name /kanji-review/deploy/DOMAIN_NAME --value <値>
   ```

4. GitHub Actions 用のロールを作る。GitHub の OIDC プロバイダーは、アカウントにあるものを使う(作らない)。
   2026年7月15日以降に作ったリポジトリは、`sub` に数値の ID が入る。

   ```powershell
   $r = gh api repos/<owner>/kanji-review | ConvertFrom-Json
   $env:GITHUB_SUBJECT = "repo:$($r.owner.login)@$($r.owner.id)/$($r.name)@$($r.id):ref:refs/heads/main"
   cd infra; npm ci
   npx cdk deploy -c target=deploy-role --profile <プロファイル>
   ```

5. GitHub のリポジトリに、シークレット `AWS_DEPLOY_ROLE_ARN`(4のロールの ARN)を登録する。

## デプロイ

リポジトリ変数 `DEPLOY_ENABLED` を `true` にすると、`main` への push のたびに `deploy.yml` がデプロイします。
それまではデプロイしません。

手元から行う場合は、先に差分を確かめます。

```powershell
scripts/deploy.ps1 -Profile <プロファイル> -DiffOnly
scripts/deploy.ps1 -Profile <プロファイル>
```

## 使う人の登録

ログインできるだけでは使えません。父と母の Cognito の `sub` を、同じ家族の名前で登録します。

```powershell
cd backend
$env:DYNAMODB_TABLE = "kanji-review"; $env:AWS_DEFAULT_REGION = "ap-northeast-1"
python -m scripts.add_family_member --sub <Cognito の sub> --family <家族の名前>
```
