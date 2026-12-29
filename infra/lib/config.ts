export const REPO = 'kanji-review';

/** 環境に固有の値。リポジトリには書かず、環境変数で受け取る。 */
export interface Config {
  account: string;
  domainName: string;
  hostedZoneId: string;
  certificateArn: string;
  userPoolId: string;
  userPoolClientId: string;
  /** 空なら AI の例文作成を使わない */
  bedrockModelId: string;
}

export function required(name: string): string {
  const value = process.env[name];
  if (!value) throw new Error(`環境変数 ${name} がありません`);
  return value;
}

export function loadConfig(): Config {
  return {
    account: required('CDK_DEFAULT_ACCOUNT'),
    domainName: required('DOMAIN_NAME'),
    hostedZoneId: required('HOSTED_ZONE_ID'),
    certificateArn: required('CERTIFICATE_ARN'),
    userPoolId: required('COGNITO_USER_POOL_ID'),
    userPoolClientId: required('COGNITO_CLIENT_ID'),
    bedrockModelId: process.env.BEDROCK_MODEL_ID ?? '',
  };
}
