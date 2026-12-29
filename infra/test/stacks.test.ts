import * as cdk from 'aws-cdk-lib';
import { Match, Template } from 'aws-cdk-lib/assertions';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { KanjiReviewApiStack } from '../lib/api-stack.ts';
import type { Config } from '../lib/config.ts';
import { KanjiReviewDeployRoleStack } from '../lib/deploy-role-stack.ts';
import { KanjiReviewWebStack } from '../lib/web-stack.ts';

const account = '111111111111';
const config: Config = {
  account,
  domainName: 'example.com',
  hostedZoneId: 'ZEXAMPLE',
  certificateArn: `arn:aws:acm:us-east-1:${account}:certificate/example`,
  userPoolId: 'ap-northeast-1_example',
  userPoolClientId: 'client',
  bedrockModelId: 'global.anthropic.example',
};

function synth(changes: Partial<Config> = {}) {
  const folder = mkdtempSync(join(tmpdir(), 'kanji-'));
  writeFileSync(join(folder, 'index.html'), '');
  const app = new cdk.App();
  const props = { crossRegionReferences: true, config: { ...config, ...changes } };
  const api = new KanjiReviewApiStack(app, 'Api', {
    ...props,
    env: { account, region: 'ap-northeast-1' },
    lambdaPackage: folder,
  });
  const web = new KanjiReviewWebStack(app, 'Web', {
    ...props,
    env: { account, region: 'us-east-1' },
    apiDomainName: api.apiDomainName,
    frontendDist: folder,
  });
  return { api: Template.fromStack(api), web: Template.fromStack(web) };
}

const { api, web } = synth();

test('ログインしていない要求を通す経路がない', () => {
  const routes = Object.values(api.findResources('AWS::ApiGatewayV2::Route'));
  assert.ok(routes.length > 0);
  for (const route of routes) assert.equal(route.Properties.AuthorizationType, 'JWT');
});

test('データは消えないようにする', () => {
  api.hasResource('AWS::DynamoDB::Table', {
    DeletionPolicy: 'Retain',
    Properties: { DeletionProtectionEnabled: true, TableName: 'kanji-review' },
  });
});

test('Bedrock は設定したモデルだけを許可し、設定がなければ許可しない', () => {
  api.hasResourceProperties('AWS::IAM::Policy', {
    PolicyDocument: {
      Statement: Match.arrayWith([
        Match.objectLike({
          Action: 'bedrock:InvokeModel',
          Resource: [
            'arn:aws:bedrock:*::foundation-model/anthropic.example',
            `arn:aws:bedrock:ap-northeast-1:${account}:inference-profile/global.anthropic.example`,
          ],
        }),
      ]),
    },
  });
  assert.ok(!JSON.stringify(synth({ bedrockModelId: '' }).api.toJSON()).includes('bedrock:InvokeModel'));
});

test('CloudFront の無料プランの制限に収まる', () => {
  web.hasResourceProperties('AWS::PricingPlanManager::Subscription', { PlanFamily: 'CloudFront', PlanTier: 'FREE' });
  const [acl] = Object.values(web.findResources('AWS::WAFv2::WebACL'));
  assert.ok(acl?.Properties.Rules.length <= 5);
  web.resourceCountIs('AWS::CloudFront::CachePolicy', 0);
  web.resourceCountIs('AWS::CloudFront::ResponseHeadersPolicy', 0);
  web.resourceCountIs('AWS::CloudFront::OriginRequestPolicy', 0);
});

test('デプロイ用ロールは main ブランチだけが使える', () => {
  const role = (githubSubject: string) =>
    Template.fromStack(
      new KanjiReviewDeployRoleStack(new cdk.App(), 'Role', { env: { account, region: 'ap-northeast-1' }, githubSubject }),
    );
  const subject = 'repo:octocat@1/kanji-review@2:ref:refs/heads/main';
  role(subject).hasResourceProperties('AWS::IAM::Role', {
    AssumeRolePolicyDocument: {
      Statement: [
        Match.objectLike({
          Condition: {
            StringEquals: {
              'token.actions.githubusercontent.com:aud': 'sts.amazonaws.com',
              'token.actions.githubusercontent.com:sub': subject,
            },
          },
        }),
      ],
    },
  });
  assert.throws(() => role('repo:octocat/*'));
});
