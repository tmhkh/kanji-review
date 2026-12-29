import DeleteIcon from '@mui/icons-material/Delete';
import EditIcon from '@mui/icons-material/Edit';
import {
  Box,
  Button,
  Checkbox,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  IconButton,
  List,
  ListItem,
  ListItemButton,
  ListItemText,
  Stack,
  TextField,
  Typography,
} from '@mui/material';
import { useCallback, useEffect, useState } from 'react';
import { api, type Child, type Entry, KIND_LABELS, messageOf, type Sheet } from './api';

interface Props {
  child: Child;
  onDone: (message: string) => void;
  onError: (message: string) => void;
}

const MAX_QUESTIONS = 60;

const formatDate = (iso: string) =>
  new Date(iso).toLocaleString('ja-JP', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' });

/** プリントを新しいタブで開く。通信のあとに開くと止められるので、先にタブを開いておく。 */
async function openSheet(load: () => Promise<string>): Promise<void> {
  const tab = window.open('', '_blank');
  if (!tab) throw new Error('新しいタブを開けませんでした。ポップアップを許可してください');
  try {
    const url = URL.createObjectURL(new Blob([await load()], { type: 'text/html;charset=utf-8' }));
    tab.location.href = url;
    window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
  } catch (error) {
    tab.close();
    throw error;
  }
}

export function PrintTab({ child, onDone, onError }: Props) {
  const [entries, setEntries] = useState<Entry[] | null>(null);
  const [sheets, setSheets] = useState<Sheet[]>([]);
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());
  const [editing, setEditing] = useState<Entry | null>(null);
  const [busy, setBusy] = useState(false);

  const reload = useCallback(async () => {
    try {
      const [newEntries, newSheets] = await Promise.all([api.entries(child.id), api.sheets(child.id)]);
      setEntries(newEntries);
      setSheets(newSheets);
    } catch (error) {
      onError(messageOf(error));
    }
  }, [child.id, onError]);

  useEffect(() => void reload(), [reload]);

  const run = async (action: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await action();
    } catch (error) {
      onError(messageOf(error));
    }
    await reload();
    setBusy(false);
  };

  const create = (body: { entry_ids?: string[]; limit?: number }) =>
    run(() =>
      openSheet(async () => {
        const sheet = await api.createSheet(child.id, body);
        setSelected(new Set());
        if (sheet.skipped.length > 0) onDone(`まだ習っていない漢字があるため、出題しませんでした: ${sheet.skipped.join('、')}`);
        return api.sheetHtml(child.id, sheet.id);
      }),
    );

  const toggle = (id: string) => {
    const next = new Set(selected);
    if (!next.delete(id)) next.add(id);
    setSelected(next);
  };

  if (entries === null) return <Typography color="text.secondary">読み込んでいます…</Typography>;
  if (entries.length === 0 && sheets.length === 0) {
    return <Typography>まだ記録がありません。「記録」から登録してください。</Typography>;
  }

  return (
    <Stack spacing={2}>
      <Button size="large" variant="contained" disabled={busy || entries.length === 0} onClick={() => void create({ limit: 20 })}>
        おまかせで復習プリントを作る(20問まで)
      </Button>
      <Button
        variant="outlined"
        disabled={busy || selected.size === 0 || selected.size > MAX_QUESTIONS}
        onClick={() => void create({ entry_ids: [...selected] })}
      >
        選んだ{selected.size}問で作る{selected.size > MAX_QUESTIONS && `(${MAX_QUESTIONS}問まで)`}
      </Button>

      <Typography variant="h6">間違えた漢字({entries.length})</Typography>
      <List disablePadding>
        {entries.map((e) => (
          <ListItem
            key={e.id}
            disablePadding
            secondaryAction={
              <>
                <IconButton aria-label={`${e.word}の例文を直す`} disabled={busy} onClick={() => setEditing(e)}>
                  <EditIcon />
                </IconButton>
                <IconButton
                  edge="end"
                  aria-label={`${e.word}を消す`}
                  disabled={busy}
                  onClick={() => {
                    if (!window.confirm(`「${e.word}」の記録を消しますか?`)) return;
                    if (selected.has(e.id)) toggle(e.id);
                    void run(() => api.deleteEntry(child.id, e.id));
                  }}
                >
                  <DeleteIcon />
                </IconButton>
              </>
            }
            sx={{ '& .MuiListItemButton-root': { pr: 12 } }}
          >
            <ListItemButton onClick={() => toggle(e.id)}>
              <Checkbox
                edge="start"
                tabIndex={-1}
                checked={selected.has(e.id)}
                slotProps={{ input: { 'aria-label': `${e.word}を選ぶ` } }}
              />
              <ListItemText
                primary={`${e.word}(${e.reading})`}
                secondary={`${e.miss_count}回${e.kind ? `・${KIND_LABELS[e.kind]}` : ''}・${e.sentence || '例文なし'}`}
              />
            </ListItemButton>
          </ListItem>
        ))}
      </List>

      {sheets.length > 0 && (
        <Box>
          <Typography variant="h6">作ったプリント</Typography>
          <List disablePadding>
            {sheets.map((s) => (
              <ListItemButton
                key={s.id}
                disabled={busy}
                onClick={() => void run(() => openSheet(() => api.sheetHtml(child.id, s.id)))}
              >
                <ListItemText primary={`${formatDate(s.created_at)}(${s.question_count}問)`} secondary="もう一度開く" />
              </ListItemButton>
            ))}
          </List>
        </Box>
      )}

      {editing && (
        <SentenceDialog
          child={child}
          entry={editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            void reload();
          }}
          onError={onError}
        />
      )}
    </Stack>
  );
}

interface SentenceDialogProps {
  child: Child;
  entry: Entry;
  onClose: () => void;
  onSaved: () => void;
  onError: (message: string) => void;
}

function SentenceDialog({ child, entry, onClose, onSaved, onError }: SentenceDialogProps) {
  const [sentence, setSentence] = useState(entry.sentence);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      await api.updateSentence(child.id, entry.id, sentence);
      onSaved();
    } catch (error) {
      onError(messageOf(error));
      setBusy(false);
    }
  };
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="xs">
      <DialogTitle>「{entry.word}」の例文</DialogTitle>
      <DialogContent>
        <TextField
          fullWidth
          label="例文"
          helperText="言葉をそのままの形で1回入れてください"
          value={sentence}
          onChange={(e) => setSentence(e.target.value)}
          sx={{ mt: 1 }}
        />
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>やめる</Button>
        <Button variant="contained" disabled={busy} onClick={() => void save()}>
          保存
        </Button>
      </DialogActions>
    </Dialog>
  );
}
