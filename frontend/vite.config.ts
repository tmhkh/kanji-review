import react from '@vitejs/plugin-react';
import { createHash } from 'node:crypto';
import { defineConfig, loadEnv, type Plugin } from 'vite';

/** 公開用の画面に CSP を入れる。開発中は Vite がインラインのスクリプトを使うので入れない。 */
function productionHtml(cognitoDomain: string | undefined): Plugin {
  // プリントは blob: で開くので、この CSP を引き継ぐ。プリントの「印刷する」ボタンだけを許可する
  const printButton = createHash('sha256').update('window.print()').digest('base64');
  const csp = [
    "default-src 'none'",
    `script-src 'self' 'unsafe-hashes' 'sha256-${printButton}'`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    `connect-src 'self' ${cognitoDomain ?? ''}`.trim(),
    "base-uri 'none'",
    "form-action 'none'",
  ].join('; ');
  return {
    name: 'production-html',
    apply: 'build',
    enforce: 'post',
    transformIndexHtml: () => [
      { tag: 'meta', attrs: { 'http-equiv': 'Content-Security-Policy', content: csp }, injectTo: 'head-prepend' },
    ],
    generateBundle: {
      order: 'post',
      handler(_, bundle) {
        const html = bundle['index.html'];
        if (html?.type !== 'asset') throw new Error('index.html がありません');
        // ログイン後に戻ってくる /callback でも、同じ画面を返す
        this.emitFile({ type: 'asset', fileName: 'callback', source: html.source });
      },
    },
  };
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_');
  const proxy = { '/api': 'http://127.0.0.1:8000' };
  return {
    plugins: [react(), productionHtml(env.VITE_COGNITO_DOMAIN)],
    // Cognito に登録したポートなので、使用中でも別のポートに変えない
    server: { port: 5180, strictPort: true, proxy },
    preview: { port: 5180, strictPort: true, proxy },
  };
});
