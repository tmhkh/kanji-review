import * as cdk from 'aws-cdk-lib';
import { fileURLToPath } from 'node:url';
import { KanjiReviewApiStack } from '../lib/api-stack.ts';
import { loadConfig, required } from '../lib/config.ts';
import { KanjiReviewDeployRoleStack } from '../lib/deploy-role-stack.ts';
import { KanjiReviewWebStack } from '../lib/web-stack.ts';

const app = new cdk.App();
const path = (relative: string) => fileURLToPath(new URL(relative, import.meta.url));

if (app.node.tryGetContext('target') === 'deploy-role') {
  new KanjiReviewDeployRoleStack(app, 'KanjiReviewDeployRoleStack', {
    env: { account: required('CDK_DEFAULT_ACCOUNT'), region: 'ap-northeast-1' },
    githubSubject: required('GITHUB_SUBJECT'),
  });
} else {
  const config = loadConfig();
  const api = new KanjiReviewApiStack(app, 'KanjiReviewApiStack', {
    env: { account: config.account, region: 'ap-northeast-1' },
    crossRegionReferences: true,
    config,
    lambdaPackage: path('../../backend/.lambda_package'),
  });
  new KanjiReviewWebStack(app, 'KanjiReviewWebStack', {
    env: { account: config.account, region: 'us-east-1' },
    crossRegionReferences: true,
    config,
    apiDomainName: api.apiDomainName,
    frontendDist: path('../../frontend/dist'),
  });
}
