import * as cdk from 'aws-cdk-lib';
import * as acm from 'aws-cdk-lib/aws-certificatemanager';
import * as cloudfront from 'aws-cdk-lib/aws-cloudfront';
import * as origins from 'aws-cdk-lib/aws-cloudfront-origins';
import * as pricing from 'aws-cdk-lib/aws-pricingplanmanager';
import * as route53 from 'aws-cdk-lib/aws-route53';
import * as targets from 'aws-cdk-lib/aws-route53-targets';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as s3deploy from 'aws-cdk-lib/aws-s3-deployment';
import * as wafv2 from 'aws-cdk-lib/aws-wafv2';
import type { Construct } from 'constructs';
import { type Config, REPO } from './config.ts';

interface WebStackProps extends cdk.StackProps {
  config: Config;
  apiDomainName: string;
  /** frontend/dist */
  frontendDist: string;
}

function managedRule(name: string, priority: number): wafv2.CfnWebACL.RuleProperty {
  return {
    name,
    priority,
    overrideAction: { none: {} },
    statement: { managedRuleGroupStatement: { vendorName: 'AWS', name } },
    visibilityConfig: { metricName: name, cloudWatchMetricsEnabled: true, sampledRequestsEnabled: true },
  };
}

/**
 * 画面の配信と WAF。CloudFront 用の WAF と証明書がバージニアにしか置けないので、ここだけ us-east-1 に作る。
 *
 * CloudFront の無料プランの制限に合わせている: WAF ルールは5つまで、独自のキャッシュポリシーと
 * 独自のレスポンスヘッダーポリシーは使えない。そのため CSP は frontend/index.html の meta に入れている。
 */
export class KanjiReviewWebStack extends cdk.Stack {
  constructor(scope: Construct, id: string, props: WebStackProps) {
    super(scope, id, props);
    const { config } = props;

    const webAcl = new wafv2.CfnWebACL(this, 'WebAcl', {
      name: REPO,
      scope: 'CLOUDFRONT',
      defaultAction: { allow: {} },
      visibilityConfig: { metricName: REPO, cloudWatchMetricsEnabled: true, sampledRequestsEnabled: true },
      rules: [
        {
          name: 'RateLimit',
          priority: 0,
          action: { block: {} },
          statement: { rateBasedStatement: { limit: 1000, aggregateKeyType: 'IP' } }, // 5分あたり
          visibilityConfig: { metricName: 'RateLimit', cloudWatchMetricsEnabled: true, sampledRequestsEnabled: true },
        },
        managedRule('AWSManagedRulesAmazonIpReputationList', 1),
        managedRule('AWSManagedRulesCommonRuleSet', 2),
        managedRule('AWSManagedRulesKnownBadInputsRuleSet', 3),
      ],
    });

    const bucket = new s3.Bucket(this, 'Frontend', {
      bucketName: `${REPO}-frontend-${this.account}`,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      // 入っているのはビルドした画面だけで、いつでも作り直せる
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
    });

    const host = `${REPO}.${config.domainName}`;
    const distribution = new cloudfront.Distribution(this, 'Distribution', {
      comment: REPO,
      domainNames: [host],
      certificate: acm.Certificate.fromCertificateArn(this, 'Certificate', config.certificateArn),
      minimumProtocolVersion: cloudfront.SecurityPolicyProtocol.TLS_V1_2_2021,
      httpVersion: cloudfront.HttpVersion.HTTP2_AND_3,
      defaultRootObject: 'index.html',
      webAclId: webAcl.attrArn,
      defaultBehavior: {
        origin: origins.S3BucketOrigin.withOriginAccessControl(bucket),
        viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
        cachePolicy: cloudfront.CachePolicy.CACHING_OPTIMIZED,
        responseHeadersPolicy: cloudfront.ResponseHeadersPolicy.SECURITY_HEADERS,
      },
      additionalBehaviors: {
        '/api/*': {
          origin: new origins.HttpOrigin(props.apiDomainName, {
            originSslProtocols: [cloudfront.OriginSslPolicy.TLS_V1_2],
          }),
          allowedMethods: cloudfront.AllowedMethods.ALLOW_ALL,
          viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.HTTPS_ONLY,
          cachePolicy: cloudfront.CachePolicy.CACHING_DISABLED,
          originRequestPolicy: cloudfront.OriginRequestPolicy.ALL_VIEWER_EXCEPT_HOST_HEADER,
          responseHeadersPolicy: cloudfront.ResponseHeadersPolicy.SECURITY_HEADERS,
        },
      },
    });

    // 無料プラン。WAF の固定費もこれに含まれる。従量課金には自動で切り替わらない
    new pricing.CfnSubscription(this, 'FreePlan', {
      planFamily: 'CloudFront',
      planTier: 'FREE',
      resourceArns: [distribution.distributionArn, webAcl.attrArn],
    });

    const pages = ['index.html', 'callback'];
    const source = s3deploy.Source.asset(props.frontendDist);
    const assets = new s3deploy.BucketDeployment(this, 'DeployAssets', {
      sources: [source],
      destinationBucket: bucket,
      exclude: pages,
      cacheControl: [s3deploy.CacheControl.fromString('public, max-age=31536000, immutable')],
      prune: false, // 古い画面を開いている人が、前のファイルを読めるようにする
    });
    const deployPages = new s3deploy.BucketDeployment(this, 'DeployPages', {
      sources: [source],
      destinationBucket: bucket,
      exclude: ['*'],
      include: pages,
      contentType: 'text/html; charset=utf-8',
      cacheControl: [s3deploy.CacheControl.fromString('no-cache')],
      prune: false,
      distribution,
      distributionPaths: ['/', '/index.html', '/callback'],
    });
    deployPages.node.addDependency(assets);

    const zone = route53.HostedZone.fromHostedZoneAttributes(this, 'Zone', {
      hostedZoneId: config.hostedZoneId,
      zoneName: config.domainName,
    });
    const target = route53.RecordTarget.fromAlias(new targets.CloudFrontTarget(distribution));
    new route53.ARecord(this, 'ARecord', { zone, recordName: REPO, target });
    new route53.AaaaRecord(this, 'AaaaRecord', { zone, recordName: REPO, target });

    cdk.Tags.of(this).add('name', REPO);
  }
}
