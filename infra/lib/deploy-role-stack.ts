import * as cdk from 'aws-cdk-lib';
import * as iam from 'aws-cdk-lib/aws-iam';
import type { Construct } from 'constructs';
import { REPO } from './config.ts';

interface DeployRoleStackProps extends cdk.StackProps {
  /**
   * main ブランチの GitHub Actions の sub。2026年7月15日以降に作ったリポジトリは数値の ID が入る。
   * repo:<owner>@<owner ID>/<repo>@<repo ID>:ref:refs/heads/main
   */
  githubSubject: string;
}

/** GitHub Actions がデプロイに使うロール。最初に1回だけ、管理者が手元からデプロイする。 */
export class KanjiReviewDeployRoleStack extends cdk.Stack {
  constructor(scope: Construct, id: string, props: DeployRoleStackProps) {
    super(scope, id, props);
    if (!/^repo:[\w.@-]+\/[\w.@-]+:ref:refs\/heads\/main$/.test(props.githubSubject)) {
      throw new Error('GITHUB_SUBJECT は repo:<owner>@<ID>/<repo>@<ID>:ref:refs/heads/main の形にしてください');
    }

    // OIDC プロバイダーは AWS アカウントに1つで、ほかのアプリと共有している。ここでは作らず参照だけする
    const issuer = 'token.actions.githubusercontent.com';
    const role = new iam.Role(this, 'Role', {
      roleName: `${REPO}-github-actions-deploy`,
      maxSessionDuration: cdk.Duration.hours(1),
      assumedBy: new iam.WebIdentityPrincipal(`arn:aws:iam::${this.account}:oidc-provider/${issuer}`, {
        StringEquals: { [`${issuer}:aud`]: 'sts.amazonaws.com', [`${issuer}:sub`]: props.githubSubject },
      }),
    });
    // 実際の変更は CDK の bootstrap で作られたロールが行う
    role.addToPrincipalPolicy(
      new iam.PolicyStatement({
        actions: ['sts:AssumeRole'],
        resources: ['ap-northeast-1', 'us-east-1'].flatMap((region) =>
          ['deploy', 'file-publishing', 'lookup'].map(
            (kind) => `arn:aws:iam::${this.account}:role/cdk-hnb659fds-${kind}-role-${this.account}-${region}`,
          ),
        ),
      }),
    );
    role.addToPrincipalPolicy(
      new iam.PolicyStatement({
        actions: ['ssm:GetParametersByPath'],
        resources: ['', '/*'].map(
          (suffix) => `arn:aws:ssm:${this.region}:${this.account}:parameter/${REPO}/deploy${suffix}`,
        ),
      }),
    );
    cdk.Tags.of(this).add('name', REPO);
  }
}
