import { CssBaseline } from '@mui/material';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { finishLogin } from './auth';

const root = createRoot(document.getElementById('root')!);

void finishLogin()
  .catch(() => undefined) // 失敗したらログイン画面に戻る
  .then(() =>
    root.render(
      <StrictMode>
        <CssBaseline />
        <App />
      </StrictMode>,
    ),
  );
