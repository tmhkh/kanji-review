import { Box, Button, Chip, Stack, TextField, ToggleButton, ToggleButtonGroup, Typography } from '@mui/material';
import { useEffect, useRef, useState } from 'react';
import { api, type Candidate, type Child, KIND_LABELS, type Kind, messageOf } from './api';

interface Props {
  child: Child;
  onSaved: (message: string) => void;
  onError: (message: string) => void;
}

const SINGLE_KANJI = /^[\u3400-\u9fff]$/;

export function RegisterTab({ child, onSaved, onError }: Props) {
  const [word, setWord] = useState('');
  const [reading, setReading] = useState('');
  const [sentence, setSentence] = useState('');
  const [kind, setKind] = useState<Kind | null>(null);
  const [candidates, setCandidates] = useState<Candidate[]>([]);
  const [sentences, setSentences] = useState<string[]>([]);
  const [busy, setBusy] = useState<'save' | 'suggest' | null>(null);
  const wordRef = useRef<HTMLInputElement>(null);
  const currentWord = useRef('');
  currentWord.current = word.trim();

  // 漢字1文字なら、辞書から言葉の候補を出す
  useEffect(() => {
    const char = word.trim();
    if (!SINGLE_KANJI.test(char)) return;
    let active = true;
    api.candidates(char).then(
      (found) => active && setCandidates(found),
      () => undefined, // 候補が出ないだけで、手入力はできる
    );
    return () => {
      active = false;
    };
  }, [word]);

  const changeWord = (value: string) => {
    setWord(value);
    setCandidates([]);
    setSentences([]);
  };

  const suggest = async () => {
    const asked = word.trim();
    setBusy('suggest');
    try {
      const result = await api.suggest(child.id, asked);
      if (currentWord.current !== asked) return;
      setReading((old) => old || result.reading);
      setSentences(result.sentences);
      if (result.sentences.length === 0) onError('使える例文ができませんでした。もう一度お試しください');
    } catch (error) {
      onError(messageOf(error));
    } finally {
      setBusy(null);
    }
  };

  const save = async () => {
    setBusy('save');
    try {
      const entry = await api.record(child.id, { word, reading, sentence, kind });
      onSaved(`「${entry.word}」を記録しました(${entry.miss_count}回目)`);
      changeWord('');
      setReading('');
      setSentence('');
      setKind(null);
      wordRef.current?.focus();
    } catch (error) {
      onError(messageOf(error));
    } finally {
      setBusy(null);
    }
  };

  return (
    <Stack
      component="form"
      spacing={2}
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      <TextField
        label="間違えた漢字・言葉"
        placeholder="例: 学校、味わう"
        value={word}
        onChange={(e) => changeWord(e.target.value)}
        inputRef={wordRef}
        autoComplete="off"
      />
      {candidates.length > 0 && (
        <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
          {candidates.map((c) => (
            <Chip
              key={`${c.word}/${c.reading}`}
              label={`${c.word}(${c.reading})`}
              onClick={() => {
                setWord(c.word);
                setReading(c.reading);
                setSentences([]);
              }}
            />
          ))}
        </Box>
      )}
      <TextField
        label="読み(送りがなも入れる)"
        placeholder="例: がっこう、あじわう"
        value={reading}
        onChange={(e) => setReading(e.target.value)}
        autoComplete="off"
      />
      <Box>
        <Typography variant="body2" color="text.secondary" gutterBottom>
          間違え方(なくてもよい)
        </Typography>
        <ToggleButtonGroup exclusive size="small" value={kind} onChange={(_, v: Kind | null) => setKind(v)}>
          {(Object.keys(KIND_LABELS) as Kind[]).map((k) => (
            <ToggleButton key={k} value={k}>
              {KIND_LABELS[k]}
            </ToggleButton>
          ))}
        </ToggleButtonGroup>
      </Box>
      <TextField
        label="例文(あとからでもよい)"
        helperText="言葉をそのままの形で1回入れてください"
        value={sentence}
        onChange={(e) => setSentence(e.target.value)}
        autoComplete="off"
      />
      <Button variant="outlined" disabled={!word.trim() || busy !== null} onClick={() => void suggest()}>
        {busy === 'suggest' ? '例文を作っています…' : 'AIで例文を作る'}
      </Button>
      {sentences.map((s) => (
        <Chip key={s} label={s} color={s === sentence ? 'primary' : 'default'} onClick={() => setSentence(s)} />
      ))}
      <Button type="submit" size="large" variant="contained" disabled={!word.trim() || !reading.trim() || busy !== null}>
        記録する
      </Button>
    </Stack>
  );
}
