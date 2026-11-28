import { useEffect, useMemo, useRef, useState } from 'react';
import { Check, Volume2 } from 'lucide-react';
import { toast } from 'sonner';
import { consoleApi, type TtsVoiceEntry } from '../../lib/console-api';

/**
 * Voice picker for the chat.
 *
 * The full catalogue lives in the Console; this is the shortcut people
 * actually reach for, right where they listen to the assistant. A voice
 * chosen here applies to the next spoken reply — and to the wake-word
 * daemon, which reads the same setting.
 */

const GENDER_LABEL: Record<string, string> = {
  female: 'Femme',
  male: 'Homme',
  neutral: 'Neutre',
};

function isFrench(voice: TtsVoiceEntry): boolean {
  return voice.language.toLowerCase().startsWith('fr');
}

function subtitle(voice: TtsVoiceEntry): string {
  const bits = [voice.language_name];
  if (voice.gender && voice.gender !== 'neutral') {
    bits.push(GENDER_LABEL[voice.gender] ?? voice.gender);
  }
  bits.push(voice.cloud ? 'cloud' : 'local');
  return bits.join(' · ');
}

export function VoicePicker() {
  const [open, setOpen] = useState(false);
  const [voices, setVoices] = useState<TtsVoiceEntry[]>([]);
  const [current, setCurrent] = useState('');
  const [search, setSearch] = useState('');
  const [frenchOnly, setFrenchOnly] = useState(true);
  const [busy, setBusy] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open || voices.length > 0) return;
    let cancelled = false;
    void consoleApi
      .ttsVoices()
      .then((data) => {
        if (cancelled) return;
        setVoices(data.voices ?? []);
        setCurrent(data.voice_id ?? '');
      })
      .catch(() => {
        if (!cancelled) toast.error("Catalogue de voices indisponible.");
      });
    return () => {
      cancelled = true;
    };
  }, [open, voices.length]);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  const filtered = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return voices.filter((voice) => {
      if (frenchOnly && !isFrench(voice)) return false;
      if (!needle) return true;
      return (
        voice.name.toLowerCase().includes(needle) ||
        voice.language_name.toLowerCase().includes(needle) ||
        voice.id.toLowerCase().includes(needle)
      );
    });
  }, [voices, search, frenchOnly]);

  const apply = async (voice: TtsVoiceEntry) => {
    setBusy(true);
    try {
      await consoleApi.setTtsVoice(voice.id);
      setCurrent(voice.id);
      setOpen(false);
      toast.success(`Voix : ${voice.name}`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Changement de voix impossible.');
    } finally {
      setBusy(false);
    }
  };

  const currentName =
    voices.find((voice) => voice.id === current)?.name ??
    (current ? current : 'Voix');

  return (
    <div className="relative" ref={rootRef}>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        title="Changer la voix de l'assistant"
        className="flex items-center gap-1.5 px-2 py-1.5 rounded-xl text-xs transition-colors cursor-pointer"
        style={{
          background: 'var(--color-bg-tertiary)',
          color: 'var(--color-text-secondary)',
        }}
      >
        <Volume2 size={14} />
        <span className="max-w-[9rem] truncate">{currentName}</span>
      </button>

      {open && (
        <div
          className="absolute bottom-full right-0 z-50 mb-2 w-[22rem] max-w-[80vw] rounded-xl overflow-hidden flex flex-col"
          style={{
            background: 'var(--color-bg-elevated, var(--color-bg-secondary))',
            border: '1px solid var(--color-border)',
            boxShadow: 'var(--shadow-lg)',
          }}
        >
          <div className="p-2 flex flex-col gap-2">
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Rechercher une voix…"
              className="w-full px-2 py-1.5 rounded-lg text-xs outline-none"
              style={{
                background: 'var(--color-bg-tertiary)',
                color: 'var(--color-text)',
                border: '1px solid var(--color-border)',
              }}
            />
            <label className="flex items-center gap-2 text-xs" style={{ color: 'var(--color-text-secondary)' }}>
              <input
                type="checkbox"
                checked={frenchOnly}
                onChange={(event) => setFrenchOnly(event.target.checked)}
              />
              Français uniquement
              <span style={{ color: 'var(--color-text-tertiary)' }}>
                ({filtered.length})
              </span>
            </label>
          </div>

          <div className="overflow-y-auto" style={{ maxHeight: '18rem' }}>
            {filtered.length === 0 ? (
              <p className="px-3 py-4 text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
                Aucune voix ne correspond.
              </p>
            ) : (
              filtered.map((voice) => (
                <button
                  key={voice.id}
                  type="button"
                  disabled={busy}
                  onClick={() => void apply(voice)}
                  className="w-full text-left px-3 py-2 flex items-center gap-2 hover:bg-[var(--color-bg-tertiary)] disabled:opacity-50 cursor-pointer"
                  style={{ border: 'none', background: 'transparent' }}
                >
                  <span className="w-4 shrink-0" style={{ color: 'var(--color-accent)' }}>
                    {voice.id === current && <Check size={13} />}
                  </span>
                  <span className="flex flex-col min-w-0">
                    <span className="text-xs truncate" style={{ color: 'var(--color-text)' }}>
                      {voice.name}
                    </span>
                    <span className="text-[11px] truncate" style={{ color: 'var(--color-text-tertiary)' }}>
                      {subtitle(voice)}
                    </span>
                  </span>
                </button>
              ))
            )}
          </div>

          <a
            href="/console"
            className="px-3 py-2 text-[11px] border-t"
            style={{
              borderColor: 'var(--color-border)',
              color: 'var(--color-text-tertiary)',
              textDecoration: 'none',
            }}
          >
            Voir tout le catalogue dans la Console →
          </a>
        </div>
      )}
    </div>
  );
}
