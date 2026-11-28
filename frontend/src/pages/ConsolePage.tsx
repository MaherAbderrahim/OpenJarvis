import { useEffect, useState, type ReactElement } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'motion/react';
import {
  Activity,
  AudioLines,
  Bell,
  BookOpen,
  Bot,
  Cpu,
  Database,
  Gauge,
  GraduationCap,
  LayoutDashboard,
  MessageCircle,
  Plug,
  ShieldCheck,
  Wallet,
} from 'lucide-react';
import { checkHealth } from '../lib/api';
import { consoleApi } from '../lib/console-api';
import { ActionButton, StatusPill } from '../components/console/ConsoleKit';
import { AgentsSection, ModelsSection, OverviewSection } from '../components/console/sections/Core';
import {
  ChannelsSection,
  ConnectorsSection,
  MemorySection,
  SessionsSection,
  SkillsSection,
} from '../components/console/sections/Data';
import {
  ApprovalsSection,
  BudgetSection,
  DigestSection,
  LearningLoopSection,
  SecuritySection,
  TelemetrySection,
} from '../components/console/sections/Ops';
import { VoiceSection } from '../components/console/sections/Voice';

type SectionId =
  | 'overview'
  | 'models'
  | 'agents'
  | 'connectors'
  | 'channels'
  | 'memory'
  | 'skills'
  | 'sessions'
  | 'budget'
  | 'telemetry'
  | 'security'
  | 'voice'
  | 'digest'
  | 'approvals'
  | 'learning';

interface SectionDef {
  id: SectionId;
  label: string;
  icon: typeof Gauge;
  render: () => ReactElement;
}

const SECTIONS: SectionDef[] = [
  { id: 'overview', label: "Vue d'ensemble", icon: LayoutDashboard, render: () => <OverviewSection /> },
  { id: 'models', label: 'Modèles', icon: Cpu, render: () => <ModelsSection /> },
  { id: 'agents', label: 'Agents', icon: Bot, render: () => <AgentsSection /> },
  { id: 'connectors', label: 'Connecteurs', icon: Plug, render: () => <ConnectorsSection /> },
  { id: 'channels', label: 'Canaux', icon: MessageCircle, render: () => <ChannelsSection /> },
  { id: 'memory', label: 'Mémoire', icon: Database, render: () => <MemorySection /> },
  { id: 'skills', label: 'Compétences', icon: BookOpen, render: () => <SkillsSection /> },
  { id: 'sessions', label: 'Sessions', icon: Activity, render: () => <SessionsSection /> },
  { id: 'budget', label: 'Budget', icon: Wallet, render: () => <BudgetSection /> },
  { id: 'telemetry', label: 'Télémétrie', icon: Gauge, render: () => <TelemetrySection /> },
  { id: 'security', label: 'Sécurité', icon: ShieldCheck, render: () => <SecuritySection /> },
  { id: 'voice', label: 'Voix', icon: AudioLines, render: () => <VoiceSection /> },
  { id: 'digest', label: 'Digest', icon: Bell, render: () => <DigestSection /> },
  { id: 'approvals', label: 'Approbations', icon: Bell, render: () => <ApprovalsSection /> },
  { id: 'learning', label: 'Apprentissage', icon: GraduationCap, render: () => <LearningLoopSection /> },
];

export function ConsolePage() {
  const [active, setActive] = useState<SectionId>('overview');
  const [apiReachable, setApiReachable] = useState<boolean | null>(null);
  const [nonce, setNonce] = useState(0);
  const reduceMotion = useReducedMotion();

  useEffect(() => {
    const check = () => {
      void checkHealth().then(setApiReachable).catch(() => setApiReachable(false));
    };
    check();
    const interval = setInterval(check, 15000);
    return () => clearInterval(interval);
  }, []);

  const current = SECTIONS.find((section) => section.id === active) ?? SECTIONS[0];

  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden">
      {/* Floating translucent toolbar — the content scrolls underneath it. */}
      <div className="relative z-10 shrink-0 px-4 pt-4">
        <div className="ap-glass flex flex-col gap-3 rounded-2xl px-4 py-3">
          <div className="flex items-center gap-3">
            <h1 className="ap-title" style={{ color: 'var(--color-text)' }}>
              Console
            </h1>
            <StatusPill
              label={apiReachable === null ? 'Connexion' : apiReachable ? 'En ligne' : 'Hors ligne'}
              tone={apiReachable === null ? 'idle' : apiReachable ? 'live' : 'error'}
            />
            <div className="ml-auto flex items-center gap-2">
              <ActionButton
                onClick={() => {
                  setNonce((n) => n + 1);
                  void consoleApi.health().catch(() => undefined);
                }}
              >
                Rafraîchir
              </ActionButton>
            </div>
          </div>

          <div className="ap-fade-x -mx-1 overflow-x-auto px-1 pb-0.5">
            <nav className="flex items-center gap-1">
              {SECTIONS.map((section) => {
                const isActive = section.id === active;
                return (
                  <button
                    key={section.id}
                    type="button"
                    onClick={() => setActive(section.id)}
                    className="relative flex shrink-0 items-center gap-1.5 rounded-lg px-3 py-1.5 text-[13px] font-medium"
                    style={{ color: isActive ? 'var(--color-text)' : 'var(--color-text-secondary)' }}
                  >
                    {isActive && (
                      <motion.span
                        layoutId="ap-console-tab"
                        className="absolute inset-0 rounded-lg"
                        style={{
                          background: 'color-mix(in srgb, var(--color-surface) 92%, transparent)',
                          boxShadow: 'var(--ap-shadow-card)',
                        }}
                        transition={
                          reduceMotion ? { duration: 0.12 } : { type: 'spring', bounce: 0, duration: 0.35 }
                        }
                      />
                    )}
                    <span className="relative z-10 flex items-center gap-1.5">
                      <section.icon size={14} />
                      {section.label}
                    </span>
                  </button>
                );
              })}
            </nav>
          </div>
        </div>
      </div>

      {/* Content */}
      <div className="ap-fade-y relative z-0 flex-1 overflow-y-auto px-4 pb-8 pt-4">
        <AnimatePresence mode="wait" initial={false}>
          <motion.div
            key={`${current.id}-${nonce}`}
            initial={reduceMotion ? { opacity: 0 } : { opacity: 0, y: 10 }}
            animate={reduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
            exit={reduceMotion ? { opacity: 0 } : { opacity: 0, y: -6 }}
            transition={
              reduceMotion
                ? { duration: 0.15 }
                : { type: 'spring', bounce: 0, duration: 0.4 }
            }
          >
            {current.render()}
          </motion.div>
        </AnimatePresence>
      </div>
    </div>
  );
}
