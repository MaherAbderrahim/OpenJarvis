import { useEffect, useMemo, useRef, useState } from 'react';
import { AudioLines, Cloud, Mic, Play, RefreshCw, Save, Square, Volume2 } from 'lucide-react';
import {
  ActionButton,
  ErrorNote,
  JsonBlock,
  KeyValue,
  Panel,
  Skeleton,
  StatTile,
  StatusPill,
  useAsyncData,
} from '../ConsoleKit';
import { consoleApi, type TtsVoiceEntry } from '../../../lib/console-api';
import { synthesizeSpeech, transcribeAudio } from '../../../lib/api';

// ---------------------------------------------------------------------------
// Voice section — the microphone-to-reply chain, made visible and tunable.
// ---------------------------------------------------------------------------

type GenderFilter = 'all' | 'female' | 'male';

const GENDER_LABEL: Record<string, string> = {
  female: 'Femme',
  male: 'Homme',
  neutral: 'Neutre',
};

function isFrench(voice: TtsVoiceEntry): boolean {
  return voice.language.toLowerCase().startsWith('fr');
}

/** Label of a voice inside the <select>: name, language, gender, locality. */
function optionLabel(voice: TtsVoiceEntry): string {
  const bits = [voice.name, voice.language_name];
  if (voice.gender && voice.gender !== 'neutral') {
    bits.push(GENDER_LABEL[voice.gender] ?? voice.gender);
  }
  bits.push(voice.engine === 'legacy' ? 'ro-botique' : voice.cloud ? 'cloud' : 'local');
  return bits.join(' · ');
}

export function VoiceSection() {
  const stt = useAsyncData(() => consoleApi.speechHealth(), []);
  const tts = useAsyncData(() => consoleApi.ttsHealth(), []);
  const voices = useAsyncData(() => consoleApi.ttsVoices(), []);

  const [selected, setSelected] = useState('');
  const [speed, setSpeed] = useState(1);
  const [search, setSearch] = useState('');
  const [frenchOnly, setFrenchOnly] = useState(true);
  const [gender, setGender] = useState<GenderFilter>('all');
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);

  const audioRef = useRef<HTMLAudioElement | null>(null);

  useEffect(() => {
    const data = voices.data;
    if (!data) return;
    setSelected((current) => current || data.voice_id || '');
    setSpeed((current) => (current === 1 ? data.speed ?? 1 : current));
  }, [voices.data]);

  // Release the audio element when leaving the section.
  useEffect(
    () => () => {
      audioRef.current?.pause();
      audioRef.current = null;
    },
    [],
  );

  const catalog = useMemo<TtsVoiceEntry[]>(() => voices.data?.voices ?? [], [voices.data]);

  const filtered = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return catalog.filter((voice) => {
      if (frenchOnly && !isFrench(voice)) return false;
      if (gender !== 'all' && voice.gender !== gender) return false;
      if (!needle) return true;
      return (
        voice.name.toLowerCase().includes(needle) ||
        voice.id.toLowerCase().includes(needle) ||
        voice.language_name.toLowerCase().includes(needle)
      );
    });
  }, [catalog, frenchOnly, gender, search]);

  const groups = useMemo(() => {
    const map = new Map<string, TtsVoiceEntry[]>();
    for (const voice of filtered) {
      const list = map.get(voice.backend) ?? [];
      list.push(voice);
      map.set(voice.backend, list);
    }
    return [...map.entries()];
  }, [filtered]);

  const current = catalog.find((voice) => voice.id === selected) ?? null;

  const applyVoice = async () => {
    setSaving(true);
    setError(null);
    setSaved(null);
    try {
      const result = await consoleApi.setTtsVoice(selected || undefined, speed);
      setSaved(String(result.voice_id ?? selected));
      await voices.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  };

  const playSample = async () => {
    setPlaying(true);
    setError(null);
    try {
      const blob = await synthesizeSpeech(
        'Bonjour, je suis Jarvis. Votre configuration vocale est opérationnelle.',
        selected ? { voiceId: selected, speed } : { speed },
      );
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      audioRef.current = audio;
      audio.onended = () => {
        URL.revokeObjectURL(url);
        setPlaying(false);
      };
      audio.onerror = () => {
        URL.revokeObjectURL(url);
        setPlaying(false);
        setError("Lecture impossible de l'échantillon.");
      };
      await audio.play();
    } catch (err) {
      setPlaying(false);
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const sttRecord = useMicTest((text) => setError(null), (message) => setError(message));

  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile
          label="Reconnaissance"
          value={stt.loading ? '…' : stt.error ? 'Erreur' : 'Prête'}
          hint={String(stt.data?.backend ?? 'faster-whisper')}
          tone={stt.error ? 'error' : 'success'}
        />
        <StatTile
          label="Synthèse"
          value={tts.loading ? '…' : tts.error ? 'Erreur' : 'Prête'}
          hint={String(tts.data?.backend ?? '—')}
          tone={tts.error ? 'error' : 'success'}
        />
        <StatTile
          label="Voix active"
          value={
            <span className="text-[15px] leading-tight">
              {current?.name ?? String(tts.data?.voice_id ?? '—')}
            </span>
          }
          hint={current ? `${current.language_name} · ${GENDER_LABEL[current.gender] ?? current.gender}` : undefined}
          tone="accent"
        />
        <StatTile label="Vitesse" value={Number(tts.data?.speed ?? 1).toFixed(2)} unit="×" />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel
          title="Catalogue de voix"
          subtitle="Voix humaines installées ou en ligne — la sélection est enregistrée dans config.toml"
          icon={<Volume2 size={15} />}
          actions={
            <ActionButton icon={<RefreshCw size={13} />} onClick={() => void voices.reload()}>
              Actualiser
            </ActionButton>
          }
        >
          {voices.loading ? (
            <Skeleton rows={2} />
          ) : voices.error ? (
            <ErrorNote message={voices.error} onRetry={voices.reload} />
          ) : catalog.length === 0 ? (
            <p className="ap-caption" style={{ color: 'var(--color-text-secondary)' }}>
              Aucune voix disponible sur cette machine.
            </p>
          ) : (
            <div className="flex flex-col gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <input
                  type="search"
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="Rechercher une voix…"
                  className="ap-control flex-1 min-w-[10rem] appearance-none"
                />
                <select
                  value={gender}
                  onChange={(event) => setGender(event.target.value as GenderFilter)}
                  className="ap-control appearance-none"
                >
                  <option value="all">Tous les genres</option>
                  <option value="female">Femmes</option>
                  <option value="male">Hommes</option>
                </select>
              </div>

              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={frenchOnly}
                  onChange={(event) => setFrenchOnly(event.target.checked)}
                />
                <span className="ap-caption" style={{ color: 'var(--color-text-secondary)' }}>
                  Français uniquement ({catalog.filter(isFrench).length} voix)
                </span>
              </label>

              <label className="flex flex-col gap-1.5">
                <span className="ap-caption" style={{ color: 'var(--color-text-secondary)' }}>
                  Voix — {filtered.length} affichée{filtered.length > 1 ? 's' : ''}
                </span>
                <select
                  value={selected}
                  onChange={(event) => setSelected(event.target.value)}
                  className="ap-control w-full appearance-none"
                >
                  {groups.map(([backend, list]) => (
                    <optgroup key={backend} label={list[0].backend_label ?? backend}>
                      {list.map((voice) => (
                        <option key={voice.id} value={voice.id}>
                          {optionLabel(voice)}
                        </option>
                      ))}
                    </optgroup>
                  ))}
                </select>
              </label>

              {current && (
                <div
                  className="rounded-xl px-3.5 py-3"
                  style={{
                    background: 'color-mix(in srgb, var(--color-surface) 58%, transparent)',
                    border: '1px solid var(--ap-edge-light)',
                  }}
                >
                  <div className="ap-micro" style={{ color: 'var(--color-text-secondary)' }}>
                    Voix sélectionnée
                  </div>
                  <p className="ap-body mt-1" style={{ color: 'var(--color-text)' }}>
                    {current.name}
                  </p>
                  <KeyValue
                    items={[
                      ['Moteur', current.engine === 'legacy' ? 'Legacy (robotique)' : 'Neural'],
                      ['Genre', GENDER_LABEL[current.gender] ?? current.gender],
                      ['Langue', current.language_name],
                      ['Exécution', current.cloud ? 'Cloud (texte envoyé à Microsoft)' : 'Locale'],
                    ]}
                  />
                </div>
              )}

              <label className="flex flex-col gap-1.5">
                <span className="ap-caption" style={{ color: 'var(--color-text-secondary)' }}>
                  Vitesse — {speed.toFixed(2)}×
                </span>
                <input
                  type="range"
                  min={0.5}
                  max={2}
                  step={0.05}
                  value={speed}
                  onChange={(event) => setSpeed(Number(event.target.value))}
                />
              </label>

              <div className="flex items-center gap-2">
                <ActionButton
                  variant="primary"
                  icon={<Save size={13} />}
                  loading={saving}
                  onClick={() => void applyVoice()}
                >
                  Appliquer
                </ActionButton>
                <ActionButton
                  icon={playing ? <Square size={13} /> : <Play size={13} />}
                  loading={playing}
                  onClick={() => void playSample()}
                >
                  Écouter
                </ActionButton>
                {saved && <StatusPill label={`Enregistré : ${saved}`} tone="live" />}
              </div>

              {error && <ErrorNote message={error} />}
            </div>
          )}
        </Panel>

        <Panel
          title="Test du micro"
          subtitle="Enregistrez quelques secondes, la transcription locale revient immédiatement"
          icon={<Mic size={15} />}
        >
          <div className="flex flex-col gap-3">
            <div className="flex items-center gap-2">
              <ActionButton
                variant={sttRecord.recording ? 'danger' : 'primary'}
                icon={sttRecord.recording ? <Square size={13} /> : <Mic size={13} />}
                loading={sttRecord.transcribing}
                onClick={() => void sttRecord.toggle()}
              >
                {sttRecord.recording
                  ? 'Arrêter'
                  : sttRecord.transcribing
                    ? 'Transcription…'
                    : 'Enregistrer'}
              </ActionButton>
              {sttRecord.recording && <StatusPill label="Écoute…" tone="warn" />}
            </div>

            {sttRecord.text !== null && (
              <div
                className="rounded-xl px-3.5 py-3"
                style={{
                  background: 'color-mix(in srgb, var(--color-surface) 58%, transparent)',
                  border: '1px solid var(--ap-edge-light)',
                }}
              >
                <div className="ap-micro" style={{ color: 'var(--color-text-secondary)' }}>
                  Transcription
                </div>
                <p className="ap-body mt-1" style={{ color: 'var(--color-text)' }}>
                  {sttRecord.text || '(rien de détecté)'}
                </p>
              </div>
            )}

            {sttRecord.error && <ErrorNote message={sttRecord.error} />}

            <KeyValue
              items={[
                ['Backend STT', String(stt.data?.backend ?? '—')],
                ['Backend TTS', String(tts.data?.backend ?? '—')],
                ['Voix', String(tts.data?.voice_id ?? '—')],
                ['Voix au catalogue', String(catalog.length)],
              ]}
            />
          </div>
        </Panel>
      </div>

      <Panel
        title="État brut"
        icon={catalog.length && catalog[0].cloud ? <Cloud size={15} /> : <AudioLines size={15} />}
      >
        <div className="grid gap-3 lg:grid-cols-2">
          <JsonBlock value={stt.data ?? {}} />
          <JsonBlock value={tts.data ?? {}} />
        </div>
      </Panel>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Microphone test helper — records a short clip and transcribes it locally.
// ---------------------------------------------------------------------------

function useMicTest(
  onText: (text: string) => void,
  onError: (message: string) => void,
) {
  const [recording, setRecording] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const streamRef = useRef<MediaStream | null>(null);
  const timerRef = useRef<number | null>(null);

  useEffect(
    () => () => {
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
      streamRef.current?.getTracks().forEach((track) => track.stop());
    },
    [],
  );

  const start = async () => {
    setError(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setError("Ce navigateur n'expose pas d'accès au microphone.");
      onError("Ce navigateur n'expose pas d'accès au microphone.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      const recorder = new MediaRecorder(stream);
      chunksRef.current = [];
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) chunksRef.current.push(event.data);
      };
      recorder.start();
      recorderRef.current = recorder;
      setRecording(true);
      // Auto-stop so a forgotten recording never keeps the microphone open.
      timerRef.current = window.setTimeout(() => void stop(), 8000);
    } catch {
      setError('Accès au microphone refusé.');
      onError('Accès au microphone refusé.');
    }
  };

  const stop = async () => {
    const recorder = recorderRef.current;
    if (!recorder || recorder.state !== 'recording') return;
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    setRecording(false);
    setTranscribing(true);

    await new Promise<void>((resolve) => {
      recorder.onstop = () => resolve();
      recorder.stop();
    });

    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;

    const blob = new Blob(chunksRef.current, {
      type: recorder.mimeType || 'audio/webm',
    });
    chunksRef.current = [];

    try {
      const result = await transcribeAudio(blob, 'recording.webm');
      setText(result.text);
      onText(result.text);
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Transcription impossible.';
      setError(message);
      onError(message);
    } finally {
      setTranscribing(false);
    }
  };

  return {
    recording,
    transcribing,
    text,
    error,
    toggle: () => (recorderRef.current?.state === 'recording' ? stop() : start()),
  };
}
