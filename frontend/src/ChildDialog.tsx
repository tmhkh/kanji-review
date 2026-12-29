import { Button, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Stack, TextField } from '@mui/material';
import { useState } from 'react';
import { api, type Child, messageOf } from './api';

interface Props {
  child: Child | null; // null なら新しく追加する
  onClose: () => void;
  onSaved: (child: Child) => void;
  onDeleted: () => void;
  onError: (message: string) => void;
}

export function ChildDialog({ child, onClose, onSaved, onDeleted, onError }: Props) {
  const [nickname, setNickname] = useState(child?.nickname ?? '');
  const [grade, setGrade] = useState(child?.grade ?? 1);
  const [busy, setBusy] = useState(false);

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    try {
      await action();
    } catch (error) {
      onError(messageOf(error));
      setBusy(false);
    }
  };

  const save = () =>
    run(async () => {
      const body = { nickname, grade };
      onSaved(child ? await api.updateChild(child.id, body) : await api.createChild(body));
    });

  const remove = () => {
    if (!child || !window.confirm(`${child.nickname}の記録とプリントをすべて消します。元に戻せません。消しますか?`)) return;
    void run(async () => {
      await api.deleteChild(child.id);
      onDeleted();
    });
  };

  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="xs">
      <DialogTitle>{child ? '子供の設定' : '子供を追加'}</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ pt: 1 }}>
          <TextField
            label="ニックネーム"
            helperText="本名でなくてかまいません。プリントには印刷しません"
            value={nickname}
            onChange={(e) => setNickname(e.target.value)}
            slotProps={{ htmlInput: { maxLength: 20 } }}
          />
          <TextField select label="学年" value={grade} onChange={(e) => setGrade(Number(e.target.value))}>
            {[1, 2, 3, 4, 5, 6].map((g) => (
              <MenuItem key={g} value={g}>
                小学{g}年生
              </MenuItem>
            ))}
          </TextField>
        </Stack>
      </DialogContent>
      <DialogActions>
        {child && (
          <Button color="error" disabled={busy} onClick={remove} sx={{ mr: 'auto' }}>
            消す
          </Button>
        )}
        <Button onClick={onClose}>やめる</Button>
        <Button variant="contained" disabled={busy || !nickname.trim()} onClick={() => void save()}>
          保存
        </Button>
      </DialogActions>
    </Dialog>
  );
}
