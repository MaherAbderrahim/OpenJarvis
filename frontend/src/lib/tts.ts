import { create } from 'zustand';
import { synthesizeSpeech, fetchTtsHealth } from './api';
import { toSpeakableText } from './message-text';

export type TtsState = 'idle' | 'loading' | 'speaking';

/**
 * Voice output is a single shared resource: one utterance at a time, for the
 * whole app. The state lives in one store rather than per component, because a
 * per-component hook would give every message its own audio element -- two
 * replies would then talk over each other, and autoplay would make that the
 * normal case rather than the exception.
 */
interface TtsStore {
  state: TtsState;
  /** id of the message currently loading or speaking, if any. */
  speakingId: string | null;
  error: string | null;
  /** Message whose read-aloud attempt failed, if any. */
  errorId: string | null;
  /** null until the health probe has answered. */
  available: boolean | null;
  /** Last message spoken by autoplay, so a re-render never repeats it. */
  autoSpokenId: string | null;
  speak: (id: string, text: string) => Promise<void>;
  stop: () => void;
  ensureHealth: () => Promise<void>;
  markAutoSpoken: (id: string) => void;
}

// Playback handles are not render state -- keeping them out of the store avoids
// re-rendering every subscriber when an audio element is swapped.
let audio: HTMLAudioElement | null = null;
let objectUrl: string | null = null;
let controller: AbortController | null = null;
let token = 0;
let healthProbe: Promise<void> | null = null;

// Autoplay policy: a reply is spoken long after the click that sent it, so the
// user gesture is gone by then and `new Audio().play()` is rejected with
// "play() can only be initiated by a user gesture". An AudioContext that was
// created and resumed *during* a gesture stays unlocked for the rest of the
// page's life, so playing through it needs no further gesture.
let audioContext: AudioContext | null = null;
let contextSource: AudioBufferSourceNode | null = null;

function unlockAudioContext(): void {
  if (audioContext) {
    if (audioContext.state === 'suspended') void audioContext.resume();
    return;
  }
  try {
    const Ctor =
      window.AudioContext ??
      (window as unknown as { webkitAudioContext?: typeof AudioContext })
        .webkitAudioContext;
    if (!Ctor) return;
    audioContext = new Ctor();
    void audioContext.resume();
  } catch {
    audioContext = null;
  }
}

if (typeof window !== 'undefined') {
  // Capture phase so the context is armed even if the gesture is consumed by
  // a component that stops propagation.
  window.addEventListener('pointerdown', unlockAudioContext, {
    capture: true,
    once: true,
  });
  window.addEventListener('keydown', unlockAudioContext, {
    capture: true,
    once: true,
  });
}

/** Only a stream ending in the active conversation may trigger autoplay. */
export function shouldAutoplayFinishedReply(
  previousStreamingConversationId: string | null,
  activeId: string | null,
  streamIsActive: boolean,
  lastMessage: { id: string; role: string } | undefined,
  autoSpokenId: string | null,
): boolean {
  return previousStreamingConversationId !== null
    && previousStreamingConversationId === activeId
    && !streamIsActive
    && lastMessage !== undefined
    && lastMessage.role === 'assistant'
    && lastMessage.id !== autoSpokenId;
}

function teardown(): void {
  if (contextSource) {
    try {
      contextSource.stop();
    } catch {
      // Already finished -- nothing to stop.
    }
    contextSource = null;
  }
  if (audio) {
    // Detach first: clearing src re-runs the media load algorithm, which fails
    // on an empty source and dispatches an `error` event. With the handler
    // still attached that surfaces as a bogus "Playback failed" after every
    // successful utterance.
    audio.onended = null;
    audio.onerror = null;
    audio.pause();
    audio.src = '';
    audio = null;
  }
  if (objectUrl) {
    URL.revokeObjectURL(objectUrl);
    objectUrl = null;
  }
  if (controller) {
    controller.abort();
    controller = null;
  }
}

/** Play *blob* through the unlocked AudioContext, or fall back to an element. */
async function playBlob(
  id: string,
  blob: Blob,
  mine: number,
  setState: (partial: Partial<TtsStore>) => void,
): Promise<boolean> {
  const ctx = audioContext;
  if (ctx && ctx.state === 'running') {
    try {
      const buffer = await ctx.decodeAudioData(await blob.arrayBuffer());
      if (mine !== token) return true;
      const source = ctx.createBufferSource();
      source.buffer = buffer;
      source.connect(ctx.destination);
      contextSource = source;
      source.onended = () => {
        if (mine !== token) return;
        contextSource = null;
        setState({ state: 'idle', speakingId: null });
      };
      source.start();
      setState({ state: 'speaking', speakingId: id });
      return true;
    } catch {
      // Decoding failed (unsupported container) -- fall through to the
      // HTMLAudioElement path below.
      contextSource = null;
    }
  }

  const url = URL.createObjectURL(blob);
  objectUrl = url;
  const el = new Audio(url);
  audio = el;

  el.onended = () => {
    if (mine !== token) return;
    teardown();
    setState({ state: 'idle', speakingId: null });
  };
  el.onerror = () => {
    if (mine !== token) return;
    teardown();
    setState({
      state: 'idle',
      speakingId: null,
      error: 'Playback failed',
      errorId: id,
    });
  };

  await el.play();
  if (mine === token) setState({ state: 'speaking', speakingId: id });
  return true;
}

export const useTtsStore = create<TtsStore>((set, get) => ({
  state: 'idle',
  speakingId: null,
  error: null,
  errorId: null,
  available: null,
  autoSpokenId: null,

  ensureHealth: () => {
    if (healthProbe) return healthProbe;
    healthProbe = fetchTtsHealth()
      .then((health) => {
        set({ available: health.available });
        if (!health.available) healthProbe = null;
      })
      .catch(() => {
        set({ available: false });
        healthProbe = null;
      });
    return healthProbe;
  },

  markAutoSpoken: (id: string) => set({ autoSpokenId: id }),

  speak: async (id: string, text: string) => {
    const trimmed = toSpeakableText(text);
    if (!trimmed) return;

    // Bump before teardown so a synthesis still in flight is both aborted and
    // fenced off by the token, even if the abort loses the race.
    token += 1;
    const mine = token;
    teardown();
    set({ state: 'loading', speakingId: id, error: null, errorId: null });

    const ac = new AbortController();
    controller = ac;

    try {
      const blob = await synthesizeSpeech(trimmed, { signal: ac.signal });
      if (mine !== token) return;

      unlockAudioContext();
      await playBlob(id, blob, mine, set);
    } catch (err) {
      if (mine !== token) return;
      if (err instanceof DOMException && err.name === 'AbortError') return;
      teardown();
      set({
        state: 'idle',
        speakingId: null,
        error: err instanceof Error ? err.message : 'Speech synthesis failed',
        errorId: id,
      });
    }
  },

  stop: () => {
    token += 1;
    teardown();
    set({ state: 'idle', speakingId: null, error: null, errorId: null });
  },
}));

/** Test seam: reset module-level playback handles between cases. */
export function __resetTtsForTests(): void {
  teardown();
  token = 0;
  healthProbe = null;
  useTtsStore.setState({
    state: 'idle',
    speakingId: null,
    error: null,
    errorId: null,
    available: null,
    autoSpokenId: null,
  });
}
