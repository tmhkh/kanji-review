import AddIcon from '@mui/icons-material/Add';
import SettingsIcon from '@mui/icons-material/Settings';
import { Alert, AppBar, Box, Button, Chip, Container, IconButton, Snackbar, Stack, Tab, Tabs, Toolbar, Typography } from '@mui/material';
import { useCallback, useEffect, useState } from 'react';
import { api, ApiError, type Child, messageOf } from './api';
import { authEnabled, login, logout } from './auth';
import { ChildDialog } from './ChildDialog';
import { PrintTab } from './PrintTab';
import { RegisterTab } from './RegisterTab';

const CHILD_KEY = 'kanji.child';

type State = { status: 'loading' } | { status: 'login' } | { status: 'error'; message: string } | { status: 'ready' };

export function App() {
  const [state, setState] = useState<State>({ status: 'loading' });
  const [children, setChildren] = useState<Child[]>([]);
  const [childId, setChildId] = useState(() => localStorage.getItem(CHILD_KEY));
  const [tab, setTab] = useState<'register' | 'print'>('register');
  const [dialog, setDialog] = useState<{ child: Child | null } | null>(null);
  const [notice, setNotice] = useState<{ message: string; severity: 'success' | 'error' } | null>(null);

  const onDone = useCallback((message: string) => setNotice({ message, severity: 'success' }), []);
  const onError = useCallback((message: string) => setNotice({ message, severity: 'error' }), []);

  const reload = useCallback(async () => {
    try {
      setChildren(await api.children());
      setState({ status: 'ready' });
    } catch (error) {
      const needsLogin = authEnabled && error instanceof ApiError && error.status === 401;
      setState(needsLogin ? { status: 'login' } : { status: 'error', message: messageOf(error) });
    }
  }, []);

  useEffect(() => void reload(), [reload]);

  const select = (id: string) => {
    localStorage.setItem(CHILD_KEY, id);
    setChildId(id);
  };

  const child = children.find((c) => c.id === childId) ?? children[0];

  return (
    <>
      <AppBar position="static">
        <Toolbar>
          <Typography variant="h6" component="h1" sx={{ flexGrow: 1 }}>
            漢字の復習
          </Typography>
          {authEnabled && state.status !== 'login' && (
            <Button color="inherit" onClick={logout}>
              ログアウト
            </Button>
          )}
        </Toolbar>
      </AppBar>
      <Container maxWidth="sm" sx={{ py: 2 }}>
        {state.status === 'loading' && <Typography color="text.secondary">読み込んでいます…</Typography>}
        {state.status === 'login' && (
          <Button fullWidth size="large" variant="contained" onClick={() => void login()}>
            ログイン
          </Button>
        )}
        {state.status === 'error' && (
          <Alert severity="error" action={<Button onClick={() => void reload()}>やり直す</Button>}>
            {state.message}
          </Alert>
        )}
        {state.status === 'ready' && (
          <Stack spacing={2}>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, alignItems: 'center' }}>
              {children.map((c) => (
                <Chip
                  key={c.id}
                  label={`${c.nickname}(${c.grade}年)`}
                  color={c.id === child?.id ? 'primary' : 'default'}
                  onClick={() => select(c.id)}
                />
              ))}
              <Chip icon={<AddIcon />} variant="outlined" label="子供を追加" onClick={() => setDialog({ child: null })} />
              {child && (
                <IconButton size="small" aria-label="子供の設定" onClick={() => setDialog({ child })}>
                  <SettingsIcon />
                </IconButton>
              )}
            </Box>
            {child ? (
              <>
                <Tabs variant="fullWidth" value={tab} onChange={(_, v: 'register' | 'print') => setTab(v)}>
                  <Tab value="register" label="記録" />
                  <Tab value="print" label="一覧・プリント" />
                </Tabs>
                {/* 子供を切り替えたら、入力の途中や選択を持ち越さない */}
                {tab === 'register' ? (
                  <RegisterTab key={child.id} child={child} onSaved={onDone} onError={onError} />
                ) : (
                  <PrintTab key={child.id} child={child} onDone={onDone} onError={onError} />
                )}
              </>
            ) : (
              <Typography>はじめに「子供を追加」を押してください。</Typography>
            )}
          </Stack>
        )}
      </Container>
      {dialog && (
        <ChildDialog
          child={dialog.child}
          onClose={() => setDialog(null)}
          onSaved={(saved) => {
            setDialog(null);
            select(saved.id);
            void reload();
          }}
          onDeleted={() => {
            setDialog(null);
            void reload();
          }}
          onError={onError}
        />
      )}
      <Snackbar open={notice !== null} autoHideDuration={6000} onClose={(_, reason) => reason !== 'clickaway' && setNotice(null)}>
        <Alert severity={notice?.severity ?? 'success'} onClose={() => setNotice(null)}>
          {notice?.message}
        </Alert>
      </Snackbar>
    </>
  );
}
