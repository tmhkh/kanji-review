import * as cdk from 'aws-cdk-lib';
import * as apigw from 'aws-cdk-lib/aws-apigatewayv2';
import { HttpJwtAuthorizer } from 'aws-cdk-lib/aws-apigatewayv2-authorizers';
import { HttpLambdaIntegration } from 'aws-cdk-lib/aws-apigatewayv2-integrations';
import * as dynamodb from 'aws-cdk-lib/aws-dynamodb';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as lambda from 'aws-cdk-lib/aws-lambda';
import * as logs from 'aws-cdk-lib/aws-logs';
import type { Construct } from 'constructs';
import { type Config, REPO } from './config.ts';

interface ApiStackProps extends cdk.StackProps {
  config: Config;
  /** scripts/build-lambda で作ったフォルダー */
  lambdaPackage: string;
}

/** データと API(東京リージョン)。 */
export class KanjiReviewApiStack extends cdk.Stack {
  readonly apiDomainName: string;

  constructor(scope: Construct, id: string, props: ApiStackProps) {
    super(scope, id, props);
    const { config } = props;

    const table = new dynamodb.Table(this, 'Table', {
      tableName: REPO,
      partitionKey: { name: 'PK', type: dynamodb.AttributeType.STRING },
      sortKey: { name: 'SK', type: dynamodb.AttributeType.STRING },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      pointInTimeRecoverySpecification: { pointInTimeRecoveryEnabled: true },
      deletionProtection: true,
      removalPolicy: cdk.RemovalPolicy.RETAIN,
    });

    const handler = new lambda.Function(this, 'Api', {
      functionName: `${REPO}-api`,
      runtime: lambda.Runtime.PYTHON_3_12,
      architecture: lambda.Architecture.ARM_64,
      handler: 'app.lambda_handler.handler',
      code: lambda.Code.fromAsset(props.lambdaPackage),
      memorySize: 512,
      timeout: cdk.Duration.seconds(29), // API Gateway の上限(30秒)より短くする
      logGroup: new logs.LogGroup(this, 'ApiLogs', {
        retention: logs.RetentionDays.ONE_MONTH,
        removalPolicy: cdk.RemovalPolicy.DESTROY,
      }),
      environment: {
        DYNAMODB_TABLE: table.tableName,
        COGNITO_REGION: this.region,
        COGNITO_USER_POOL_ID: config.userPoolId,
        COGNITO_CLIENT_ID: config.userPoolClientId,
        BEDROCK_REGION: this.region,
        BEDROCK_MODEL_ID: config.bedrockModelId,
      },
    });
    table.grant(handler, 'dynamodb:GetItem', 'dynamodb:Query', 'dynamodb:PutItem', 'dynamodb:DeleteItem');

    if (config.bedrockModelId) {
      // 「global.」などの推論プロファイルは、プロファイルと、転送先の基盤モデルの両方の許可がいる
      const foundationModel = config.bedrockModelId.replace(/^[a-z]+\.(?=anthropic\.)/, '');
      const resources = [`arn:aws:bedrock:*::foundation-model/${foundationModel}`];
      if (foundationModel !== config.bedrockModelId) {
        resources.push(`arn:aws:bedrock:${this.region}:${this.account}:inference-profile/${config.bedrockModelId}`);
      }
      handler.addToRolePolicy(new iam.PolicyStatement({ actions: ['bedrock:InvokeModel'], resources }));
    }

    // CloudFront を通らずに直接呼ばれても、ログインしていない要求は Lambda まで届かない
    const authorizer = new HttpJwtAuthorizer(
      'CognitoAuthorizer',
      `https://cognito-idp.${this.region}.amazonaws.com/${config.userPoolId}`,
      { jwtAudience: [config.userPoolClientId] },
    );
    const api = new apigw.HttpApi(this, 'HttpApi', { apiName: `${REPO}-api`, createDefaultStage: false });
    new apigw.HttpStage(this, 'DefaultStage', {
      httpApi: api,
      stageName: '$default',
      autoDeploy: true,
      throttle: { rateLimit: 10, burstLimit: 20 },
    });
    api.addRoutes({
      path: '/api/{proxy+}',
      methods: [apigw.HttpMethod.GET, apigw.HttpMethod.POST, apigw.HttpMethod.PUT, apigw.HttpMethod.DELETE],
      integration: new HttpLambdaIntegration('ApiIntegration', handler),
      authorizer,
    });

    this.apiDomainName = `${api.apiId}.execute-api.${this.region}.amazonaws.com`;
    cdk.Tags.of(this).add('name', REPO);
  }
}
